// Second build: the face check that runs on the Keycloak login page.
// One script and one stylesheet in dist/keycloak-face/, served by register-id.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  publicDir: false,
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    outDir: "dist/keycloak-face",
    emptyOutDir: true,
    lib: {
      entry: "src/keycloakFace.tsx",
      name: "RegisterIdFace",
      formats: ["iife"],
      fileName: () => "register-id-face.js",
      cssFileName: "register-id-face",
    },
  },
});
