/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"IBM Plex Sans"', '"IBM Plex Sans Arabic"', "system-ui", "sans-serif"],
        display: ['"Bricolage Grotesque Variable"', '"IBM Plex Sans"', "system-ui", "sans-serif"],
      },
      colors: {
        ink: { DEFAULT: "#15183A", soft: "#1F2350", line: "#2D3270" },
        brand: { DEFAULT: "#3846D4", dark: "#2A35A8", soft: "#E8EAFB" },
        surface: "#F5F6FA",
        pos: { DEFAULT: "#16946B", soft: "#DDF4EB" },
        neg: { DEFAULT: "#D43F5A", soft: "#FBE3E8" },
        neu: { DEFAULT: "#7A8499", soft: "#E9ECF2" },
        warn: { DEFAULT: "#C97A0B", soft: "#FCEFD6" },
      },
      borderRadius: { xl: "14px", lg: "10px", md: "8px" },
    },
  },
  plugins: [],
};
