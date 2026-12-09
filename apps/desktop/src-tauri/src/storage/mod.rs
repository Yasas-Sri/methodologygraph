//! Library index in SQLite (architecture.md §7, ADR 0007). Only an index: project folders are
//! canonical, and `rebuild` restores the index from them if the database is lost or stale.

use std::path::Path;

use rusqlite::{Connection, OptionalExtension, params};

use crate::project::{ProjectStatus, ProjectSummary};

#[derive(Debug, thiserror::Error)]
pub enum IndexError {
    #[error("library index: {0}")]
    Sqlite(#[from] rusqlite::Error),
    #[error("library index has unknown status '{0}'")]
    BadStatus(String),
}

/// Each entry upgrades the schema by one version (`PRAGMA user_version`). Append only.
const MIGRATIONS: &[&str] = &[
    "CREATE TABLE projects (
        id           TEXT PRIMARY KEY,
        name         TEXT NOT NULL,
        path         TEXT NOT NULL UNIQUE,
        paper_sha256 TEXT NOT NULL,
        paper_title  TEXT,
        status       TEXT NOT NULL,
        created_at   TEXT NOT NULL,
        last_opened  TEXT
    );
    CREATE INDEX projects_by_hash ON projects (paper_sha256);",
    // 2: authors for the library cards, a JSON array of strings.
    "ALTER TABLE projects ADD COLUMN authors TEXT NOT NULL DEFAULT '[]';",
];

pub struct Index {
    conn: Connection,
}

/// A row of the index: the UI summary plus what's needed to find and dedupe the project.
#[derive(Debug, Clone, PartialEq)]
pub struct IndexEntry {
    pub summary: ProjectSummary,
    pub paper_sha256: String,
    pub created_at: String,
}

impl Index {
    /// Open (creating if needed) the database at `path` and apply pending migrations.
    pub fn open(path: &Path) -> Result<Self, IndexError> {
        Self::migrate(Connection::open(path)?)
    }

    pub fn open_in_memory() -> Result<Self, IndexError> {
        Self::migrate(Connection::open_in_memory()?)
    }

    fn migrate(mut conn: Connection) -> Result<Self, IndexError> {
        let version: i64 = conn.query_row("PRAGMA user_version", [], |r| r.get(0))?;
        for (i, sql) in (0_i64..)
            .zip(MIGRATIONS)
            .skip(usize::try_from(version).unwrap_or(0))
        {
            let tx = conn.transaction()?;
            tx.execute_batch(sql)?;
            tx.pragma_update(None, "user_version", i + 1)?;
            tx.commit()?;
        }
        Ok(Self { conn })
    }

    pub fn upsert(&self, e: &IndexEntry) -> Result<(), IndexError> {
        upsert_on(&self.conn, e)
    }

    /// Most recently opened first, then newest.
    pub fn list(&self) -> Result<Vec<IndexEntry>, IndexError> {
        let mut stmt = self.conn.prepare(
            "SELECT id, name, path, paper_sha256, paper_title, status, created_at, last_opened, authors
             FROM projects ORDER BY last_opened IS NULL, last_opened DESC, created_at DESC, id",
        )?;
        let rows = stmt.query_map([], row_to_entry)?;
        Ok(rows.collect::<Result<_, _>>()?)
    }

    pub fn get(&self, id: &str) -> Result<Option<IndexEntry>, IndexError> {
        self.find("id", id)
    }

    pub fn find_by_hash(&self, sha256: &str) -> Result<Option<IndexEntry>, IndexError> {
        self.find("paper_sha256", sha256)
    }

    fn find(&self, column: &str, value: &str) -> Result<Option<IndexEntry>, IndexError> {
        let sql = format!(
            "SELECT id, name, path, paper_sha256, paper_title, status, created_at, last_opened, authors
             FROM projects WHERE {column} = ?1 LIMIT 1"
        );
        self.conn
            .query_row(&sql, [value], row_to_entry)
            .optional()
            .map_err(IndexError::from)
    }

    pub fn remove(&self, id: &str) -> Result<(), IndexError> {
        self.conn
            .execute("DELETE FROM projects WHERE id = ?1", [id])?;
        Ok(())
    }

    pub fn touch_opened(&self, id: &str, at: &str) -> Result<(), IndexError> {
        self.conn.execute(
            "UPDATE projects SET last_opened = ?2 WHERE id = ?1",
            params![id, at],
        )?;
        Ok(())
    }

    /// Replace the index with `entries` (from a folder scan), keeping `last_opened` for
    /// projects that were already known.
    pub fn replace_all(&mut self, entries: &[IndexEntry]) -> Result<(), IndexError> {
        let opened: Vec<(String, Option<String>)> = {
            let mut stmt = self.conn.prepare("SELECT id, last_opened FROM projects")?;
            stmt.query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?
                .collect::<Result<_, _>>()?
        };
        let tx = self.conn.transaction()?;
        tx.execute("DELETE FROM projects", [])?;
        for e in entries {
            let mut e = e.clone();
            if e.summary.last_opened.is_none() {
                e.summary.last_opened = opened
                    .iter()
                    .find(|(id, _)| *id == e.summary.id)
                    .and_then(|(_, t)| t.clone());
            }
            upsert_on(&tx, &e)?;
        }
        tx.commit()?;
        Ok(())
    }
}

fn upsert_on(conn: &Connection, e: &IndexEntry) -> Result<(), IndexError> {
    let s = &e.summary;
    conn.execute(
        "INSERT INTO projects (id, name, path, paper_sha256, paper_title, status, created_at, last_opened, authors)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9)
         ON CONFLICT (id) DO UPDATE SET name = ?2, path = ?3, paper_sha256 = ?4, paper_title = ?5,
           status = ?6, created_at = ?7, last_opened = COALESCE(?8, last_opened), authors = ?9",
        params![
            s.id,
            s.name,
            s.path,
            e.paper_sha256,
            s.paper_title,
            s.status.as_str(),
            e.created_at,
            s.last_opened,
            serde_json::to_string(&s.authors).unwrap_or_else(|_| "[]".into())
        ],
    )?;
    Ok(())
}

fn row_to_entry(r: &rusqlite::Row<'_>) -> rusqlite::Result<IndexEntry> {
    let status: String = r.get(5)?;
    let status = ProjectStatus::parse(&status).ok_or_else(|| {
        rusqlite::Error::FromSqlConversionFailure(
            5,
            rusqlite::types::Type::Text,
            Box::new(IndexError::BadStatus(status)),
        )
    })?;
    let authors: String = r.get(8)?;
    Ok(IndexEntry {
        summary: ProjectSummary {
            id: r.get(0)?,
            name: r.get(1)?,
            path: r.get(2)?,
            paper_title: r.get(4)?,
            authors: serde_json::from_str(&authors).unwrap_or_default(),
            status,
            last_opened: r.get(7)?,
        },
        paper_sha256: r.get(3)?,
        created_at: r.get(6)?,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn entry(id: &str, sha: &str) -> IndexEntry {
        IndexEntry {
            summary: ProjectSummary {
                id: id.into(),
                name: format!("name {id}"),
                path: format!("/p/{id}"),
                paper_title: None,
                authors: vec!["A. Author".into()],
                status: ProjectStatus::Parsing,
                last_opened: None,
            },
            paper_sha256: sha.into(),
            created_at: "2026-12-09T00:00:00Z".into(),
        }
    }

    #[test]
    fn migrations_run_once_and_are_recorded() {
        let dir = tempfile::tempdir().unwrap();
        let db = dir.path().join("library.sqlite");
        Index::open(&db)
            .unwrap()
            .upsert(&entry("p_a", "aa"))
            .unwrap();
        let again = Index::open(&db).unwrap(); // must not re-run CREATE TABLE
        let v: i64 = again
            .conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .unwrap();
        assert_eq!(v, MIGRATIONS.len() as i64);
        assert_eq!(again.list().unwrap()[0].summary.authors, ["A. Author"]);
    }

    #[test]
    fn upsert_get_find_by_hash_and_touch() {
        let index = Index::open_in_memory().unwrap();
        index.upsert(&entry("p_a", "aa")).unwrap();
        index.upsert(&entry("p_b", "bb")).unwrap();
        assert_eq!(index.find_by_hash("bb").unwrap().unwrap().summary.id, "p_b");
        assert!(index.find_by_hash("cc").unwrap().is_none());
        index.touch_opened("p_a", "2026-12-10T00:00:00Z").unwrap();
        let list = index.list().unwrap();
        assert_eq!(list[0].summary.id, "p_a", "recently opened first");
        assert_eq!(
            index
                .get("p_a")
                .unwrap()
                .unwrap()
                .summary
                .last_opened
                .as_deref(),
            Some("2026-12-10T00:00:00Z")
        );
    }
}
