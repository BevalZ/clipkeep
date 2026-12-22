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

#[derive(Serialize, Deserialize, Clone, PartialEq)]
#[serde(default, rename_all = "camelCase")]
pub struct Settings {
    pub hotkey_enabled: bool,
    pub hotkey: String,
    pub capture_images: bool,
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
    pub check_update_on_start: bool,
    pub paste_image_as_file: bool,
    pub confirm_delete: bool,
}

/// Only user-editable fields cross IPC; omitted fields keep their current values.
#[derive(Deserialize, Default)]
#[serde(default, rename_all = "camelCase", deny_unknown_fields)]
pub struct SettingsPatch {
    hotkey_enabled: Option<bool>,
    hotkey: Option<String>,
    capture_images: Option<bool>,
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
    check_update_on_start: Option<bool>,
    paste_image_as_file: Option<bool>,
    confirm_delete: Option<bool>,
}

impl SettingsPatch {
    pub fn apply(self, current: &Settings) -> Settings {
        Settings {
            hotkey_enabled: self.hotkey_enabled.unwrap_or(current.hotkey_enabled),
            hotkey: self.hotkey.unwrap_or_else(|| current.hotkey.clone()),
            capture_images: self.capture_images.unwrap_or(current.capture_images),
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
            check_update_on_start: self
                .check_update_on_start
                .unwrap_or(current.check_update_on_start),
            paste_image_as_file: self
                .paste_image_as_file
                .unwrap_or(current.paste_image_as_file),
            confirm_delete: self.confirm_delete.unwrap_or(current.confirm_delete),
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
            check_update_on_start: true,
            paste_image_as_file: false,
            confirm_delete: true,
        }
    }
}

impl Settings {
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
        let mut merged = serde_json::to_value(Self::default()).unwrap_or(Value::Null);
        let mut clean = true;
        if let (Some(target), Some(source)) = (merged.as_object_mut(), raw.as_object()) {
            for (key, value) in source {
                if !target.contains_key(key) {
                    continue; // unknown or removed setting
                }
                let previous = target.insert(key.clone(), value.clone());
                if serde_json::from_value::<Self>(Value::Object(target.clone())).is_err() {
                    clean = false;
                    match previous {
                        Some(p) => target.insert(key.clone(), p),
                        None => target.remove(key),
                    };
                }
            }
        } else {
            clean = false;
        }
        (serde_json::from_value(merged).unwrap_or_default(), clean)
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
        let (settings, clean) = match serde_json::from_str::<Value>(&text) {
            Ok(raw) => Settings::merge_tolerant(&raw),
            Err(_) => (Settings::default(), false),
        };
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
    fn valid_file_is_clean() {
        let raw = serde_json::to_value(Settings::default()).unwrap();
        assert!(Settings::merge_tolerant(&raw).1);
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
