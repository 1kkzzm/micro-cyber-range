/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
const API = process.env.VITE_API_TARGET ?? "http://localhost:8000";
export default defineConfig({
    plugins: [react(), tailwindcss()],
    server: {
        port: 5173,
        proxy: {
            "/api": API,
            "/docs": API,
            "/openapi.json": API,
            "/ws": { target: API.replace("http", "ws"), ws: true },
        },
    },
    build: {
        chunkSizeWarningLimit: 1500,
    },
    test: {
        environment: "jsdom",
        globals: true,
        setupFiles: ["./src/test-setup.ts"],
    },
});
