/** Configuration Tailwind de NetInsight by Liquid IT (compilation locale). */
module.exports = {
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
        primary: { DEFAULT: "#2455E6", 50: "#EEF3FF", 100: "#DCE6FE", 200: "#B9CDFD", 300: "#8AABFB", 400: "#4F7FF8", 500: "#2455E6", 600: "#0F46CF", 700: "#0D39A6", 800: "#0A0A0B", 900: "#0B1A42" },
        navy: { DEFAULT: "#0A0A0B", 900: "#0A1838" },
        ink: { DEFAULT: "#111827", muted: "#525866" },
        slate: { 50: "#F9FAFB", 100: "#F3F4F6", 200: "#E5E7EB", 500: "#525866" },
        canvas: "#FFFFFF",
        line: "#E5E7EB",
        liquid: { DEFAULT: "#BF286A", 50: "#FCEEF4", 100: "#F8D9E6", 600: "#A52259", 700: "#8A1C4A" },
        success: { DEFAULT: "#15803D", 50: "#EFFAF2", 700: "#15803D" },
        warning: { DEFAULT: "#A16207", 50: "#FFF7EB", 700: "#B45309" },
        danger: { DEFAULT: "#C62828", 50: "#FEF1F1", 700: "#B91C1C" },
      },
      fontFamily: {
        sans: ["Inter Variable", "Inter", "system-ui", "Segoe UI", "Roboto", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "Liberation Mono", "monospace"],
      },
      screens: { "3xl": "1920px" },
      maxWidth: { "screen-3xl": "2200px" },
    },
  },
  plugins: [],
};
