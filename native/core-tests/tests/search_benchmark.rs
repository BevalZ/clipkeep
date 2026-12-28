//! Keep the C1 experiment reproducible and confined to disposable files.
fn benchmark(mode: &str) -> String {
    let root = tempfile::tempdir().unwrap();
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_storage_perf"))
        .arg(root.path())
        .args(["100", mode])
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    assert!(root.path().read_dir().unwrap().next().is_none());
    String::from_utf8(output.stdout).unwrap()
}

#[test]
fn search_benchmark_distinguishes_lost_hits_from_extra_candidates() {
    let report = benchmark("--search");
    assert_eq!(report.matches("case=").count(), 18);
    for evidence in [
        "search builds=21 writes=21",
        "unicode61_infix fallback=lost_matches",
        "unicode61_like direct_missing=0 direct_extra=1",
        "unicode61_accent direct_missing=0 direct_extra=1",
        "trigram_short fallback=no_positive_token",
        "trigram_exact direct_missing=0 direct_extra=2",
        "trigram_case direct_missing=0 direct_extra=1",
        "trigram_exclude direct_missing=1 direct_extra=0",
        "trigram_exclude_hot:",
        "trigram_negative fallback=no_positive_token",
        "trigram_write_delete:",
    ] {
        assert!(report.contains(evidence), "{evidence} absent from {report}");
    }

    let writes = benchmark("--search-writes");
    assert!(writes.contains("search builds=1 writes=201"));
    assert!(!writes.contains("case="));
    assert_eq!(writes.matches(" build=").count(), 2);
    // One tail count per operation and engine. Never assert wall-clock values.
    assert_eq!(writes.matches("/201 max=").count(), 3 * 4);
}
