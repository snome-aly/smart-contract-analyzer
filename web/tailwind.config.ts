import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        background: "#0C0C0E",
        surface: "#141416",
        surfaceHover: "#1C1C1F",
        primary: "#4E9E8E",
        primaryDark: "#3A7A6E",
        accent: "#C47F5A",
        accentAlt: "#8B7BAE",
        text: {
          main: "#E4E4E7",
          muted: "#71717A",
          subtle: "#52525B",
          dark: "#09090B",
        },
        severity: {
          critical: "#DC2626",
          high: "#EA580C",
          medium: "#CA8A04",
          low: "#4E9E8E",
          info: "#52525B",
        },
        risk: {
          critical: "#DC2626",
          high: "#EA580C",
          medium: "#CA8A04",
          low: "#4E9E8E",
          info: "#52525B",
        }
      },
      fontFamily: {
        display: ["DM Sans", "Inter", "system-ui", "sans-serif"],
        body: ["DM Sans", "Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      borderRadius: {
        '4xl': '2rem',
        '5xl': '2.5rem',
      },
      animation: {
        'slide-up': 'slideUp 0.5s cubic-bezier(0.16, 1, 0.3, 1) forwards',
      },
      keyframes: {
        'slideUp': {
          '0%': { opacity: '0', transform: 'translateY(20px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        }
      }
    }
  },
  plugins: []
};

export default config;
