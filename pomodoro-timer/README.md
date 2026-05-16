# 番茄钟 (Pomodoro Timer)

桌面番茄钟应用，使用 Tauri 2.x 构建。

## 功能

- 🍅 番茄工作法计时器（25分钟工作 + 5分钟短休息 + 15分钟长休息）
- 🔔 桌面通知提醒
- 📊 统计追踪（今日/累计）
- 🎨 深色/浅色主题
- 📌 窗口置顶
- ⌨️ 键盘快捷键

## 快捷键

| 快捷键 | 功能 |
|--------|------|
| Space | 开始/暂停 |
| Escape | 重置 |
| Ctrl+Q | 退出 |

## 开发

```bash
# 安装依赖
npm install

# 启动开发服务器
npm run tauri dev

# 构建生产版本
npm run tauri build
```

## 技术栈

- 前端: HTML/CSS/JS (Vite)
- 后端: Rust + Tauri 2.x
- 通知: tauri-plugin-notification