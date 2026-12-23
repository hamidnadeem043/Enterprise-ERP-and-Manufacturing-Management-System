/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}", "./.storybook/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        canvas: "var(--color-bg)",
        surface: {
          DEFAULT: "var(--color-surface)",
          subtle: "var(--color-surface-subtle)",
        },
        border: {
          DEFAULT: "var(--color-border)",
          control: "var(--color-border-control)",
        },
        "page-title": "var(--color-page-title)",
        ink: {
          DEFAULT: "var(--color-text)",
          secondary: "var(--color-text-secondary)",
          placeholder: "var(--color-text-placeholder)",
        },
        sidebar: {
          bg: "var(--color-sidebar-bg)",
          heading: "var(--color-sidebar-heading)",
          text: "var(--color-sidebar-text)",
          active: "var(--color-sidebar-active)",
          "active-text": "var(--color-sidebar-active-text)",
        },
        primary: {
          DEFAULT: "var(--color-primary)",
          hover: "var(--color-primary-hover)",
          tint: "var(--color-primary-tint)",
          text: "var(--color-primary-text)",
        },
        accent: {
          DEFAULT: "var(--color-accent)",
          text: "var(--color-accent-text)",
          tint: "var(--color-accent-tint)",
        },
        success: {
          DEFAULT: "var(--color-success)",
          text: "var(--color-success-text)",
          tint: "var(--color-success-tint)",
        },
        warning: {
          DEFAULT: "var(--color-warning)",
          text: "var(--color-warning-text)",
          tint: "var(--color-warning-tint)",
          card: "var(--color-warning-card-bg)",
          "card-border": "var(--color-warning-card-border)",
        },
        danger: {
          DEFAULT: "var(--color-danger)",
          text: "var(--color-danger-text)",
          tint: "var(--color-danger-tint)",
        },
      },
      borderRadius: {
        control: "var(--radius-control)",
        panel: "var(--radius-panel)",
      },
      spacing: {
        sidebar: "220px",
      },
      boxShadow: {
        overlay: "var(--shadow-overlay)",
      },
    },
  },
  plugins: [],
};
