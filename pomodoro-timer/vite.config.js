import { defineConfig } from "vite";

export default defineConfig({
  clearScreen: false,
  root: "src",
  build: {
    outDir: "../dist",
  },
  server: {
    port: 1420,
    strictPort: true,
    watch: {
      ignored: ["**/src-tauri/**"],
    },
  },
});