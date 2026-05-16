use serde::{Deserialize, Serialize};
use std::fs;
use std::path::PathBuf;
use tauri::{AppHandle, Manager};

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct PomodoroConfig {
    pub work: u32,
    pub short_break: u32,
    pub long_break: u32,
    pub long_break_interval: u32,
    pub always_on_top: bool,
    pub theme: String,
}

impl Default for PomodoroConfig {
    fn default() -> Self {
        PomodoroConfig {
            work: 25,
            short_break: 5,
            long_break: 15,
            long_break_interval: 4,
            always_on_top: true,
            theme: "dark".to_string(),
        }
    }
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct PomodoroStats {
    pub total_pomodoros: u32,
    pub total_focus_minutes: u32,
    pub days: std::collections::HashMap<String, u32>,
}

impl Default for PomodoroStats {
    fn default() -> Self {
        PomodoroStats {
            total_pomodoros: 0,
            total_focus_minutes: 0,
            days: std::collections::HashMap::new(),
        }
    }
}

fn config_path(app: &AppHandle) -> PathBuf {
    app.path().app_config_dir().unwrap().join("pomodoro_config.json")
}

fn stats_path(app: &AppHandle) -> PathBuf {
    app.path().app_data_dir().unwrap().join("pomodoro_stats.json")
}

#[tauri::command]
pub fn load_config(app: AppHandle) -> Result<PomodoroConfig, String> {
    let path = config_path(&app);
    if !path.exists() {
        return Ok(PomodoroConfig::default());
    }
    let content = fs::read_to_string(&path).map_err(|e| e.to_string())?;
    serde_json::from_str(&content).map_err(|e| e.to_string())
}

#[tauri::command]
pub fn save_config(app: AppHandle, config: PomodoroConfig) -> Result<(), String> {
    let path = config_path(&app);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let content = serde_json::to_string_pretty(&config).map_err(|e| e.to_string())?;
    fs::write(&path, content).map_err(|e| e.to_string())
}

#[tauri::command]
pub fn load_stats(app: AppHandle) -> Result<PomodoroStats, String> {
    let path = stats_path(&app);
    if !path.exists() {
        return Ok(PomodoroStats::default());
    }
    let content = fs::read_to_string(&path).map_err(|e| e.to_string())?;
    serde_json::from_str(&content).map_err(|e| e.to_string())
}

#[tauri::command]
pub fn save_stats(app: AppHandle, stats: PomodoroStats) -> Result<(), String> {
    let path = stats_path(&app);
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    }
    let content = serde_json::to_string_pretty(&stats).map_err(|e| e.to_string())?;
    fs::write(&path, content).map_err(|e| e.to_string())
}

#[tauri::command]
pub fn set_always_on_top(app: AppHandle, on_top: bool) -> Result<(), String> {
    if let Some(window) = app.get_webview_window("main") {
        window.set_always_on_top(on_top).map_err(|e| e.to_string())?;
    }
    Ok(())
}