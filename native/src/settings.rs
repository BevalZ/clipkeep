use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::path::{Path, PathBuf};

#[derive(Serialize, Deserialize, Clone, Copy, Default, PartialEq, Debug)]
#[serde(rename_all = "lowercase")]
pub enum Density {
    Compact,
    #[default]
    Standard,
    Comfortable,
}

/// Window appearance. `System` follows the Windows app mode.
#[derive(Serialize, Deserialize, Clone, Copy, Default, PartialEq, Debug)]
#[serde(rename_all = "lowercase")]
pub enum Theme {
    #[default]
    System,
    Light,
    Dark,
}

// Accept only strings on disk and over IPC. Serde's default enum decoder
// would also accept an object such as {"mist": null}.
#[derive(Serialize, Deserialize, Clone, Copy, Default, PartialEq, Debug)]
#[serde(rename_all = "lowercase", try_from = "String")]
pub enum Material {
    #[default]
    Classic,
    Mist,
    Pure,
}

impl TryFrom<String> for Material {
    type Error = &'static str;

    fn try_from(value: String) -> Result<Self, Self::Error> {
        match value.as_str() {
            "classic" => Ok(Self::Classic),
            "mist" => Ok(Self::Mist),
            "pure" => Ok(Self::Pure),
            _ => Err("未知的界面材质"),
        }
    }
}

/// Integer percentage shared by the settings file and IPC. Only Mist uses it.
#[derive(Serialize, Deserialize, Clone, Copy, PartialEq, Debug)]
#[serde(try_from = "u8")]
pub struct PanelOpacity(u8);

impl TryFrom<u8> for PanelOpacity {
    type Error = &'static str;

    fn try_from(value: u8) -> Result<Self, Self::Error> {
        if (82..=100).contains(&value) {
            Ok(Self(value))
        } else {
            Err("背景不透明度须为 82%–100%")
        }
    }
}

#[derive(Serialize, Deserialize, Clone, PartialEq)]
#[serde(default, rename_all = "camelCase")]
pub struct Settings {
    pub hotkey_enabled: bool,
    pub hotkey: String,
    pub capture_images: bool,
    #[cfg(target_os = "linux")]
    pub linux_local_capture: bool,
    #[cfg(target_os = "macos")]
    pub mac_local_capture: bool,
    #[cfg(target_os = "macos")]
    pub mac_simulated_paste: bool,
    pub remember_position: bool,
    /// Keep the window open when it loses focus (the pin button).
    pub keep_on_blur: bool,
    pub window_x: Option<i32>,
    pub window_y: Option<i32>,
    /// Auto-trim loose history over this many MB (0 = unlimited). Favorites/pinned/grouped excluded.
    pub max_storage_mb: u64,
    pub retention_days: u16,
    pub ignored_apps: Vec<String>,
    pub mask_sensitive: bool,
    pub ignore_sensitive: bool,
    pub block_sensitive_sync: bool,
    pub density: Density,
    pub theme: Theme,
    pub material: Material,
    pub panel_opacity: PanelOpacity,
    pub check_update_on_start: bool,
    pub paste_image_as_file: bool,
    pub confirm_delete: bool,
    /// Keep the local MCP bridge disabled until the user explicitly enables it.
    pub mcp_enabled: bool,
}

/// Only user-editable fields cross IPC; omitted fields keep their current values.
#[derive(Deserialize, Default)]
#[serde(default, rename_all = "camelCase", deny_unknown_fields)]
pub struct SettingsPatch {
    hotkey_enabled: Option<bool>,
    hotkey: Option<String>,
    capture_images: Option<bool>,
    #[cfg(target_os = "linux")]
    linux_local_capture: Option<bool>,
    #[cfg(target_os = "macos")]
    mac_local_capture: Option<bool>,
    #[cfg(target_os = "macos")]
    mac_simulated_paste: Option<bool>,
    remember_position: Option<bool>,
    keep_on_blur: Option<bool>,
    max_storage_mb: Option<u64>,
    retention_days: Option<u16>,
    ignored_apps: Option<Vec<String>>,
    mask_sensitive: Option<bool>,
    ignore_sensitive: Option<bool>,
    block_sensitive_sync: Option<bool>,
    density: Option<Density>,
    theme: Option<Theme>,
    material: Option<Material>,
    panel_opacity: Option<PanelOpacity>,
    check_update_on_start: Option<bool>,
    paste_image_as_file: Option<bool>,
    confirm_delete: Option<bool>,
    mcp_enabled: Option<bool>,
}

impl SettingsPatch {
    pub fn apply(self, current: &Settings) -> Settings {
        Settings {
            hotkey_enabled: self.hotkey_enabled.unwrap_or(current.hotkey_enabled),
            hotkey: self.hotkey.unwrap_or_else(|| current.hotkey.clone()),
            capture_images: self.capture_images.unwrap_or(current.capture_images),
            #[cfg(target_os = "linux")]
            linux_local_capture: self
                .linux_local_capture
                .unwrap_or(current.linux_local_capture),
            #[cfg(target_os = "macos")]
            mac_local_capture: self.mac_local_capture.unwrap_or(current.mac_local_capture),
            #[cfg(target_os = "macos")]
            mac_simulated_paste: self
                .mac_simulated_paste
                .unwrap_or(current.mac_simulated_paste),
            remember_position: self.remember_position.unwrap_or(current.remember_position),
            keep_on_blur: self.keep_on_blur.unwrap_or(current.keep_on_blur),
            max_storage_mb: self.max_storage_mb.unwrap_or(current.max_storage_mb),
            retention_days: self.retention_days.unwrap_or(current.retention_days),
            ignored_apps: self
                .ignored_apps
                .unwrap_or_else(|| current.ignored_apps.clone()),
            mask_sensitive: self.mask_sensitive.unwrap_or(current.mask_sensitive),
            ignore_sensitive: self.ignore_sensitive.unwrap_or(current.ignore_sensitive),
            block_sensitive_sync: self
                .block_sensitive_sync
                .unwrap_or(current.block_sensitive_sync),
            density: self.density.unwrap_or(current.density),
            theme: self.theme.unwrap_or(current.theme),
            material: self.material.unwrap_or(current.material),
            panel_opacity: self.panel_opacity.unwrap_or(current.panel_opacity),
            check_update_on_start: self
                .check_update_on_start
                .unwrap_or(current.check_update_on_start),
            paste_image_as_file: self
                .paste_image_as_file
                .unwrap_or(current.paste_image_as_file),
            confirm_delete: self.confirm_delete.unwrap_or(current.confirm_delete),
            mcp_enabled: crate::mcp::SUPPORTED && self.mcp_enabled.unwrap_or(current.mcp_enabled),
            ..current.clone()
        }
    }
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            hotkey_enabled: true,
            hotkey: if cfg!(windows) {
                "win+v"
            } else {
                "ctrl+shift+v"
            }
            .into(),
            capture_images: true,
            #[cfg(target_os = "linux")]
            linux_local_capture: false,
            #[cfg(target_os = "macos")]
            mac_local_capture: false,
            #[cfg(target_os = "macos")]
            mac_simulated_paste: false,
            remember_position: false,
            keep_on_blur: false,
            window_x: None,
            window_y: None,
            max_storage_mb: 500,
            retention_days: 0,
            ignored_apps: Vec::new(),
            mask_sensitive: false,
            ignore_sensitive: false,
            block_sensitive_sync: false,
            density: Density::default(),
            theme: Theme::System,
            material: Material::default(),
            panel_opacity: PanelOpacity(88),
            check_update_on_start: true,
            paste_image_as_file: false,
            confirm_delete: true,
            mcp_enabled: false,
        }
    }
}

impl Settings {
    #[cfg(target_os = "linux")]
    pub fn allow_unknown_capture(&self) -> bool {
        self.linux_local_capture && self.ignored_apps.is_empty()
    }

    #[cfg(target_os = "macos")]
    pub fn allow_unknown_capture(&self) -> bool {
        self.mac_local_capture && self.ignored_apps.is_empty()
    }

    pub fn ignores_app(&self, name: &str) -> bool {
        self.ignored_apps
            .iter()
            .any(|app| app.trim().eq_ignore_ascii_case(name))
    }

    pub fn max_storage_bytes(&self) -> i64 {
        self.max_storage_mb
            .saturating_mul(1024 * 1024)
            .min(i64::MAX as u64) as i64
    }

    /// Applies each field of `raw` that parses on its own, so one bad value only resets itself
    /// instead of the whole file. Returns whether every field was accepted.
    fn merge_tolerant(raw: &Value) -> (Self, bool) {
        let Some(fields) = raw.as_object() else {
            return (Self::default(), false);
        };
        // Serde supplies missing defaults and ignores removed keys. Only a
        // damaged file needs to be checked one field at a time.
        if let Ok(settings) = Self::deserialize(raw) {
            return (settings, true);
        }
        let mut repaired = fields.clone();
        repaired.retain(|key, value| {
            let field = Value::Object([(key.clone(), value.clone())].into_iter().collect());
            Self::deserialize(&field).is_ok()
        });
        (
            Self::deserialize(&Value::Object(repaired)).unwrap_or_default(),
            false,
        )
    }
}

pub struct SettingsFile {
    path: PathBuf,
}

impl SettingsFile {
    pub fn new(data_dir: &Path) -> Self {
        Self {
            path: data_dir.join("settings.json"),
        }
    }

    pub fn load(&self) -> Settings {
        let Ok(text) = std::fs::read_to_string(&self.path) else {
            return Settings::default();
        };
        let (mut settings, clean) = match serde_json::from_str::<Value>(&text) {
            Ok(raw) => Settings::merge_tolerant(&raw),
            Err(_) => (Settings::default(), false),
        };
        settings.mcp_enabled &= crate::mcp::SUPPORTED;
        if !clean {
            // Keep the damaged file for inspection before it gets rewritten.
            let _ = std::fs::copy(&self.path, self.path.with_extension("json.bad"));
            if let Err(error) = self.save(&settings) {
                eprintln!("repairing settings failed: {error}");
            }
        }
        settings
    }

    pub fn save(&self, settings: &Settings) -> std::io::Result<()> {
        let json = serde_json::to_vec_pretty(settings).map_err(std::io::Error::other)?;
        crate::atomic_file::save(&self.path, &json)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn mcp_is_opt_in_and_requires_platform_support() {
        let dir = tempfile::tempdir().unwrap();
        let file = SettingsFile::new(dir.path());
        assert!(!file.load().mcp_enabled);
        let enabled: SettingsPatch = serde_json::from_str(r#"{"mcpEnabled":true}"#).unwrap();
        assert_eq!(
            enabled.apply(&Settings::default()).mcp_enabled,
            crate::mcp::SUPPORTED
        );
        file.save(&Settings {
            mcp_enabled: true,
            ..Settings::default()
        })
        .unwrap();
        assert_eq!(file.load().mcp_enabled, crate::mcp::SUPPORTED);
    }

    #[test]
    fn legacy_settings_and_privacy_rules() {
        let legacy = Settings::merge_tolerant(&serde_json::json!({"keepOnBlur": true})).0;
        assert!(!legacy.ignore_sensitive && !legacy.mask_sensitive && !legacy.block_sensitive_sync);
        assert_eq!(legacy.retention_days, 0);
        let patch: SettingsPatch = serde_json::from_value(serde_json::json!({
            "ignoredApps": ["KeePass.exe"], "retentionDays": 7, "blockSensitiveSync": true
        }))
        .unwrap();
        let current = patch.apply(&legacy);
        assert!(current.keep_on_blur && current.ignores_app("KEEPASS.EXE"));
        assert!(!current.ignores_app("OtherKeePass.exe"));
        assert!(current.block_sensitive_sync && current.retention_days == 7);
    }

    #[test]
    fn independent_patches_preserve_other_changes_and_window_position() {
        let initial = Settings {
            window_x: Some(123),
            window_y: Some(456),
            ..Settings::default()
        };
        let first: SettingsPatch = serde_json::from_str(r#"{"keepOnBlur":true}"#).unwrap();
        let second: SettingsPatch = serde_json::from_str(r#"{"rememberPosition":true}"#).unwrap();
        let result = second.apply(&first.apply(&initial));
        assert!(result.keep_on_blur && result.remember_position);
        assert_eq!((result.window_x, result.window_y), (Some(123), Some(456)));
        assert_eq!(result.max_storage_mb, initial.max_storage_mb);
        assert!(serde_json::from_str::<SettingsPatch>(r#"{"windowX":0}"#).is_err());
        assert!(serde_json::from_str::<SettingsPatch>(r#"{"maxStorageMb":-1}"#).is_err());
    }

    #[test]
    fn one_bad_field_does_not_reset_the_rest() {
        let raw: Value = serde_json::json!({
            "hotkey": "ctrl+shift+v",
            "maxStorageMb": "not a number",
            "keepOnBlur": true,
            "syncKey": "leftover from an older version"
        });
        let (s, clean) = Settings::merge_tolerant(&raw);
        assert!(!clean);
        assert_eq!(s.hotkey, "ctrl+shift+v");
        assert!(s.keep_on_blur);
        assert_eq!(s.max_storage_mb, 500);
    }

    #[test]
    fn theme_defaults_to_system_and_rejects_unknown_values() {
        let (old_file, clean) = Settings::merge_tolerant(&serde_json::json!({ "hotkey": "win+v" }));
        assert!(clean);
        assert_eq!(old_file.theme, Theme::System);

        let (dark, _) = Settings::merge_tolerant(&serde_json::json!({ "theme": "dark" }));
        assert_eq!(dark.theme, Theme::Dark);

        let (bad, clean) = Settings::merge_tolerant(&serde_json::json!({ "theme": "sepia" }));
        assert!(!clean);
        assert_eq!(bad.theme, Theme::System);
    }

    #[test]
    fn material_round_trips_independently_of_theme() {
        let dir = tempfile::tempdir().unwrap();
        let file = SettingsFile::new(dir.path());
        std::fs::write(&file.path, r#"{"theme":"dark","windowX":15}"#).unwrap();
        let legacy = file.load();
        assert_eq!(legacy.material, Material::Classic);
        assert_eq!(legacy.panel_opacity, PanelOpacity(88));
        assert!(!dir.path().join("settings.json.bad").exists());

        let patch: SettingsPatch = serde_json::from_str(r#"{"material":"mist"}"#).unwrap();
        file.save(&patch.apply(&legacy)).unwrap();
        let saved = file.load();
        assert_eq!(serde_json::to_value(&saved).unwrap()["material"], "mist");
        assert_eq!(saved.theme, Theme::Dark);
        assert_eq!(saved.window_x, Some(15));
        let theme: SettingsPatch = serde_json::from_str(r#"{"theme":"system"}"#).unwrap();
        assert_eq!(theme.apply(&saved).material, Material::Mist);

        let reset: SettingsPatch = serde_json::from_str(r#"{"material":"classic"}"#).unwrap();
        assert!(reset.apply(&saved) == legacy);
        let no_change: SettingsPatch = serde_json::from_str(r#"{"material":null}"#).unwrap();
        assert!(no_change.apply(&saved) == saved);
    }

    #[test]
    fn opacity_round_trips_and_survives_an_opaque_material() {
        let dir = tempfile::tempdir().unwrap();
        let file = SettingsFile::new(dir.path());
        for opacity in [82, 88, 100] {
            let patch: SettingsPatch = serde_json::from_value(serde_json::json!({
                "material": "mist", "panelOpacity": opacity, "theme": "dark"
            }))
            .unwrap();
            let mist = patch.apply(&Settings::default());
            let pure: SettingsPatch =
                serde_json::from_str(r#"{"material":"pure","panelOpacity":null}"#).unwrap();
            file.save(&pure.apply(&mist)).unwrap();
            let saved = file.load();
            let json = serde_json::to_value(&saved).unwrap();
            assert_eq!(json["material"], "pure");
            assert_eq!(json["panelOpacity"], opacity);
            assert_eq!(saved.material, Material::Pure);
            assert_eq!(saved.theme, Theme::Dark);
            let back: SettingsPatch = serde_json::from_str(r#"{"material":"mist"}"#).unwrap();
            assert!(back.apply(&saved) == mist);
        }
    }

    #[test]
    fn invalid_opacity_rejects_the_patch_and_repairs_just_one_preference() {
        let dir = tempfile::tempdir().unwrap();
        let file = SettingsFile::new(dir.path());
        for value in [
            "81", "101", "-1", "256", "88.5", r#""88""#, "true", "[]", "{}",
        ] {
            let raw = format!(r#"{{"material":"pure","panelOpacity":{value},"theme":"dark"}}"#);
            assert!(
                serde_json::from_str::<SettingsPatch>(&raw).is_err(),
                "{raw}"
            );
            std::fs::write(&file.path, &raw).unwrap();
            let repaired = file.load();
            assert_eq!(repaired.panel_opacity, PanelOpacity(88));
            assert_eq!(repaired.material, Material::Pure);
            assert_eq!(repaired.theme, Theme::Dark);
            assert_eq!(
                std::fs::read_to_string(dir.path().join("settings.json.bad")).unwrap(),
                raw
            );
            assert!(file.load() == repaired);
        }
    }

    #[test]
    fn invalid_material_rejects_the_patch_but_only_repairs_that_field_on_disk() {
        let raw = r#"{"material":"glass","theme":"light","confirmDelete":false}"#;
        assert!(serde_json::from_str::<SettingsPatch>(raw).is_err());
        for value in [
            r#""Mist""#,
            r#""crystal""#,
            r#""aero""#,
            "1",
            "false",
            r#"{"mist":null}"#,
        ] {
            let json = format!(r#"{{"material":{value},"theme":"dark"}}"#);
            assert!(
                serde_json::from_str::<SettingsPatch>(&json).is_err(),
                "{json}"
            );
        }

        let dir = tempfile::tempdir().unwrap();
        let file = SettingsFile::new(dir.path());
        std::fs::write(&file.path, raw).unwrap();
        let repaired = file.load();
        assert_eq!(repaired.material, Material::Classic);
        assert_eq!(repaired.theme, Theme::Light);
        assert!(!repaired.confirm_delete);
        assert_eq!(
            std::fs::read_to_string(dir.path().join("settings.json.bad")).unwrap(),
            raw
        );
        let json: Value = serde_json::from_slice(&std::fs::read(file.path).unwrap()).unwrap();
        assert_eq!(json["material"], "classic");
    }

    #[test]
    fn valid_file_is_clean() {
        let raw = serde_json::to_value(Settings::default()).unwrap();
        assert!(Settings::merge_tolerant(&raw).1);
    }

    #[test]
    fn repair_preserves_valid_fields_and_only_accepts_an_object() {
        let mut raw = serde_json::json!({
            "material": "mist", "windowY": -200, "ignoredApps": ["Editor.exe"],
            "unknown": {"fromFutureVersion": true}
        });
        let (expected, clean) = Settings::merge_tolerant(&raw);
        assert!(clean);
        assert_eq!(expected.material, Material::Mist);
        assert_eq!(expected.window_y, Some(-200));
        assert!(expected.ignores_app("editor.exe"));
        raw["theme"] = Value::Null;
        raw["maxStorageMb"] = Value::from(-1);
        raw["retentionDays"] = Value::from("bad");
        let (repaired, clean) = Settings::merge_tolerant(&raw);
        assert!(!clean);
        assert!(repaired == expected);
        for invalid in [Value::Null, serde_json::json!([]), Value::from("mist")] {
            let (repaired, clean) = Settings::merge_tolerant(&invalid);
            assert!(!clean);
            assert!(repaired == Settings::default());
        }
    }

    #[test]
    fn save_reports_an_unwritable_destination() {
        let mut random = [0u8; 8];
        getrandom::fill(&mut random).unwrap();
        let missing = std::env::temp_dir().join(format!(
            "clipkeep-settings-missing-{}",
            u64::from_ne_bytes(random)
        ));
        assert!(
            SettingsFile::new(&missing)
                .save(&Settings::default())
                .is_err()
        );
    }
}

#[cfg(all(test, target_os = "linux"))]
#[test]
fn unknown_x11_sources_require_opt_in_and_no_exclusions() {
    let mut settings = Settings::default();
    assert!(!settings.allow_unknown_capture());
    let patch: SettingsPatch = serde_json::from_str(r#"{"linuxLocalCapture":true}"#).unwrap();
    settings = patch.apply(&settings);
    assert!(settings.allow_unknown_capture());
    settings.ignored_apps.push("editor".into());
    assert!(!settings.allow_unknown_capture());
}
#[cfg(all(test, target_os = "macos"))]
#[test]
fn macos_unknown_sources_require_opt_in_and_no_exclusions() {
    let mut settings = Settings::default();
    assert!(!settings.mac_simulated_paste);
    assert!(!settings.allow_unknown_capture());
    let patch: SettingsPatch = serde_json::from_str(r#"{"macLocalCapture":true}"#).unwrap();
    settings = patch.apply(&settings);
    assert!(settings.allow_unknown_capture());
    settings.ignored_apps.push("editor".into());
    assert!(!settings.allow_unknown_capture());
}
