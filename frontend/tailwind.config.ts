import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./src/app/**/*.{ts,tsx}",
    "./src/components/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        obsidian: "var(--bg-main)",
        sidebar: "var(--bg-sidebar)",
        surface: "var(--bg-card)",
        panel: "var(--bg-panel)",
        border: "var(--border-color)",
        ink: "var(--text-primary)",
        muted: "var(--text-muted)",
        teal: {
          brand: "var(--accent-teal)",
        },
        blue: {
          brand: "var(--accent-blue)",
        },
      },
      fontFamily: {
        sans: [
          "Inter",
          "ui-sans-serif",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "Segoe UI",
          "Roboto",
          "sans-serif",
        ],
        mono: [
          "JetBrains Mono",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "Monaco",
          "Consolas",
          "monospace",
        ],
      },
    },
  },
  plugins: [],
};

export default config;
