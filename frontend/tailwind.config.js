/** Configuration Tailwind de NetInsight by Liquid IT (compilation locale). */
module.exports = {
  darkMode: "class",
  safelist: ["metric-supervised", "metric-ox_success", "metric-ox_failure", "metric-anomalies"],
  content: [
    "../backend/templates/**/*.html",
    "../backend/**/templatetags/*.py",
    "../backend/**/views*.py",
    "../backend/**/navigation.py",
    "../backend/**/forms.py",
    "../backend/static/js/**/*.js",
  ],
  theme: {
    extend: {
      colors: {
        primary: { DEFAULT: "#1456F5", 50: "#EEF3FF", 100: "#DCE6FE", 200: "#B9CDFD", 300: "#8AABFB", 400: "#4F7FF8", 500: "#1456F5", 600: "#0F46CF", 700: "#0D39A6", 800: "#10265F", 900: "#0B1A42" },
        navy: { DEFAULT: "#10265F", 900: "#0A1838" },
        ink: { DEFAULT: "#102044", muted: "#64748B" },
        canvas: "#F2F6FC",
        line: "#E2E8F0",
        liquid: { DEFAULT: "#BF286A", 50: "#FCEEF4", 100: "#F8D9E6", 600: "#A52259", 700: "#8A1C4A" },
        success: { DEFAULT: "#16A34A", 50: "#EFFAF2", 700: "#15803D" },
        warning: { DEFAULT: "#D97706", 50: "#FFF7EB", 700: "#B45309" },
        danger: { DEFAULT: "#DC2626", 50: "#FEF1F1", 700: "#B91C1C" },
        night: { 950: "#0A1020", 900: "#0E172B", 800: "#152038", 700: "#1E2B47", 600: "#2A3A5C", 400: "#94A3C0", 100: "#E2E8F4" },
      },
      fontFamily: {
        sans: ["Inter Variable", "Inter", "system-ui", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "Liberation Mono", "monospace"],
      },
      boxShadow: {
        card: "0 1px 2px rgba(16, 32, 68, 0.04), 0 1px 3px rgba(16, 32, 68, 0.06)",
        pop: "0 10px 30px -10px rgba(16, 32, 68, 0.25)",
      },
      screens: { "3xl": "1920px" },
      maxWidth: { "screen-3xl": "2200px" },
    },
  },
  plugins: [],
};
