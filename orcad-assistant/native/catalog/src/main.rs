//! Input v1: id, canonical JSON identity, ISO timestamp, verified, extensions (TSV).
//! Preserve first group order and first winner on ties, like web/library.js.
use std::collections::{HashMap, HashSet};
use std::io::{self, Read};

fn preferred(input: &str) -> Result<Vec<&str>, String> {
    let mut lines = input.lines();
    if lines.next() != Some("catalog-v1") {
        return Err("expected catalog-v1".into());
    }
    let mut groups = HashMap::new();
    let mut seen = HashSet::new();
    let mut winners = Vec::new();
    for (i, line) in lines.enumerate() {
        let fields: Vec<_> = line.split('\t').collect();
        let [id, key, created, verified, ext] = fields.as_slice() else {
            return Err(format!("invalid row {}", i + 2));
        };
        if id.is_empty() || !seen.insert(*id) || key.is_empty() || created.is_empty()
            || !matches!(*verified, "0" | "1") {
            return Err(format!("invalid or duplicate row {}", i + 2));
        }
        let has = |suffix: &str| ext.split(',').any(|s| s.eq_ignore_ascii_case(suffix));
        let score = 2 * (u8::from(has("olb")) + u8::from(has("psm") && has("pad"))
            + u8::from(has("step"))) + u8::from(*verified == "1");
        let idx = *groups.entry(*key).or_insert(winners.len());
        let rank = (score, *created);
        if idx == winners.len() {
            winners.push((rank, *id));
        } else if rank > winners[idx].0 {
            winners[idx] = (rank, *id);
        }
    }
    Ok(winners.into_iter().map(|(_, id)| id).collect())
}

fn main() -> Result<(), String> {
    let mut input = String::new();
    io::stdin().read_to_string(&mut input).map_err(|e| e.to_string())?;
    for id in preferred(&input)? {
        println!("{id}");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn prefer_complete_and_preserve_group_order() {
        let rows = "catalog-v1\na\tX\t2025\t1\tolb,psm,step\nb\tY\t2025\t0\tolb\nc\tX\t2024\t0\tOLB,PSM,PAD,STEP";
        assert_eq!(preferred(rows).unwrap(), ["c", "b"]);
    }
    #[test]
    fn verified_then_latest_then_first() {
        let rows = "catalog-v1\na\tX\t2024\t1\tolb\nb\tX\t2026\t0\tolb\nc\tX\t2025\t1\tolb\nd\tX\t2025\t1\tolb";
        assert_eq!(preferred(rows).unwrap(), ["c"]);
    }
    #[test]
    fn fail_on_bad_input() {
        assert!(preferred("catalog-v2").is_err());
        assert!(preferred("catalog-v1\nx").is_err());
        assert!(preferred("catalog-v1\na\tX\t1\t1\t\na\tY\t1\t0\t").is_err());
        assert!(preferred("catalog-v1\n").unwrap().is_empty());
    }
}
