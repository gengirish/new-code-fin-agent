import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        background: "#0a0a0a",
        surface: "#141414",
        border: "#262626",
        muted: "#737373",
        "muted-foreground": "#a3a3a3",
        foreground: "#fafafa",
        accent: "#60a5fa",
        destructive: "#f87171",
        success: "#4ade80",
      },
    },
  },
  plugins: [],
};

export default config;
