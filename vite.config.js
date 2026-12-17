import react from "@vitejs/plugin-react-swc";
import { defineConfig, loadEnv } from "vite";
import autoprefixer from "autoprefixer";
import postcss from "postcss";
import prismjsPlugin from "vite-plugin-prismjs-plus";
import vitePluginDetectInput from "./vitePluginDetectInput";

const env = loadEnv("all", process.cwd());

// The Vanilla adapter also needs to contain CSS imported by legacy React components.
const vanillaComponentStyles =
  /node_modules\/@canonical\/(react-components|store-components)\//;
const layerVanillaComponents = {
  postcssPlugin: "layer-vanilla-components",
  Once(root) {
    const file = root.source?.input?.file ?? "";
    if (!vanillaComponentStyles.test(file)) {
      return;
    }

    const nodes = root.nodes.slice();
    root.removeAll();
    const layer = postcss.atRule({ name: "layer", params: "vanilla" });
    layer.append(nodes);
    root.append(layer);
  },
};

export default defineConfig({
  plugins: [
    vitePluginDetectInput({
      regex: /vite_import\(["'](.+)["']\)/g,
      glob: "./templates/**/*.html",
    }),
    prismjsPlugin({
      languages: ["python", "bash", "shell"],
    }),
    react(),
  ],
  server: {
    port: env?.VITE_PORT || 5173,
    host: true,
    cors: {
      origin: [
        "http://localhost:8045",
        "http://127.0.0.1:8045",
        "http://0.0.0.0:8045",
      ], // needed for backend integration with Flask
    },
  },
  css: {
    preprocessorOptions: {
      scss: {
        quietDeps: true,
        silenceDeprecations: ["import", "global-builtin"],
      },
    },
    postcss: {
      plugins: [layerVanillaComponents, autoprefixer()],
      map: false,
    },
  },
  resolve: {
    alias: [
      // by default react-components exports a CJS module that can't be tree-shaken, we consume the ESM instead
      {
        find: /^@canonical\/react-components$/,
        replacement: "@canonical/react-components/dist/esm",
      },
    ],
  },
  base: "./", // use the script's URL path as base when loading assets in dynamic imports
  build: {
    manifest: true,
    modulePreload: false,
    emptyOutDir: true,
    sourcemap: "hidden",
    outDir: env?.VITE_OUTDIR || "static/js/dist/vite",
    rollupOptions: {
      output: {
        entryFileNames: `[name]--[hash].js`,
        chunkFileNames: `chunks/[name]--[hash].js`,
        assetFileNames: `assets/[name]--[hash][extname]`,
      },
    },
  },
});
