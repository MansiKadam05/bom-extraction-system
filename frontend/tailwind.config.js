/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        steel: { 50: "#f4f6f8", 100: "#e6eaee", 200: "#cdd5dd", 300: "#a9b5c2", 400: "#7f8fa1", 500: "#5f7084", 600: "#4a5a6c", 700: "#3b4856", 800: "#2a343f", 900: "#1b222a" },
        safety: { 400: "#fbbf24", 500: "#f59e0b", 600: "#d97706" },
      },
      fontFamily: {
        sans: ['"Segoe UI"', "system-ui", "-apple-system", "Roboto", "sans-serif"],
        mono: ['"Cascadia Mono"', "Consolas", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
