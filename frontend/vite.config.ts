import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("/node_modules/recharts/")) return "recharts";
          if (id.includes("/node_modules/d3-")) return "chart-utils";
          if (id.includes("/node_modules/react/") || id.includes("/node_modules/scheduler/")) return "react-vendor";
        },
      },
    },
  },
});
