//! Keep the startup sampler isolated and the image stride unambiguous.
fn benchmark(count: usize, mode: &str, stride: usize) -> String {
    let root = tempfile::tempdir().unwrap();
    let output = std::process::Command::new(env!("CARGO_BIN_EXE_storage_perf"))
        .arg(root.path())
        .arg(count.to_string())
        .arg(mode)
        .arg(stride.to_string())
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
fn reports_startup_and_panel_samples_without_leaving_copies() {
    let report = benchmark(100, "--panel", 10);
    for key in [
        "open",
        "references",
        "ready",
        "image_first_cold",
        "image_first_hot",
    ] {
        let row = report
            .lines()
            .find(|line| line.starts_with(&format!("{key}: ")))
            .unwrap();
        assert!(row.contains("p50=") && row.contains("ms p95="));
    }
    assert!(report.contains("panel samples=21 image_stride=10"));
    assert!(report.contains("panel_images=10 pending=0"));
    #[cfg(target_os = "linux")]
    for phase in ["ready", "after_scan"] {
        for field in ["resident", "peak"] {
            assert!(report.contains(&format!("{phase}_{field}_kib: p50=")));
        }
    }
}

#[test]
fn stride_and_hidden_images_determine_visible_page_counts() {
    for (stride, images) in [(0, 0), (100, 1), (1, 100)] {
        let report = benchmark(100, "--panel", stride);
        assert!(report.contains(&format!("panel_images={images} pending=0")));
        assert_eq!(report.contains("image_last_hot:"), images > 81);
        assert!(!report.contains("ready:"));
    }
    let report = benchmark(1100, "--panel-mixed", 10);
    assert!(report.contains("panel_images=107 pending=3"));
    for name in ["middle", "last", "missing", "common", "cross"] {
        for cache in ["hot", "cold"] {
            assert!(report.contains(&format!("image_{name}_{cache}:")));
        }
    }
}
