import { resolve } from "node:path";
import { defineConfig } from "vite";

const projectRoot = import.meta.dirname;

export default defineConfig({
  root: resolve(projectRoot, "web_showcase"),
  envDir: projectRoot,
  build: {
    outDir: resolve(projectRoot, "dist"),
    emptyOutDir: true
  }
});
