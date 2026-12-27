/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#17211d",
        leaf: "#226b4e",
        lime: "#d8f27d",
        cream: "#f7f8f2"
      },
      boxShadow: { card: "0 14px 40px rgba(24, 43, 33, .07)" }
    }
  },
  plugins: []
};
