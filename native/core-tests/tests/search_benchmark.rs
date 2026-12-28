//! Keep the C1 experiment reproducible and confined to disposable files.
#[test]
fn search_benchmark_distinguishes_lost_hits_from_extra_candidates() {
    let root = tempfile::tempdir().unwrap();
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_storage_perf"))
        .arg(root.path())
        .args(["100", "--search"])
        .output()
        .unwrap();
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let report = String::from_utf8(output.stdout).unwrap();
    for evidence in [
        "unicode61_infix fallback=lost_matches",
        "unicode61_like direct_missing=0 direct_extra=1",
        "trigram_short fallback=no_positive_token",
        "trigram_exact direct_missing=0 direct_extra=2",
        "trigram_exclude direct_missing=1 direct_extra=0",
        "trigram_exclude_hot:",
        "trigram_negative fallback=no_positive_token",
        "trigram_write_delete:",
    ] {
        assert!(report.contains(evidence), "{evidence} absent from {report}");
    }
    assert!(root.path().read_dir().unwrap().next().is_none());
}
