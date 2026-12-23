import { useEffect } from "react";
import type { Preview } from "@storybook/react";
import { MemoryRouter } from "react-router-dom";
import i18n, { setDocumentDirection } from "../src/i18n";
import "../src/styles/global.css";

const preview: Preview = {
  globalTypes: {
    theme: {
      name: "Theme",
      description: "Color theme",
      defaultValue: "light",
      toolbar: {
        icon: "circlehollow",
        items: [
          { value: "light", title: "Light" },
          { value: "dark", title: "Dark" },
        ],
      },
    },
    locale: {
      name: "Locale",
      description: "Language and text direction",
      defaultValue: "en",
      toolbar: {
        icon: "globe",
        items: [
          { value: "en", title: "English (LTR)" },
          { value: "ur", title: "Urdu Nav (RTL)" },
        ],
      },
    },
  },
  parameters: {
    a11y: {
      // Fail accessibility test runner on any WCAG/axe violation.
      test: "error",
    },
    controls: {
      matchers: {
        color: /(background|color)$/i,
        date: /Date$/i,
      },
    },
  },
  decorators: [
    (Story, context) => {
      const theme = (context.globals.theme as "light" | "dark") ?? "light";
      const locale = (context.globals.locale as "en" | "ur") ?? "en";

      useEffect(() => {
        const root = document.documentElement;
        if (theme === "dark") {
          root.classList.add("dark");
        } else {
          root.classList.remove("dark");
        }
        i18n.changeLanguage(locale);
        setDocumentDirection(locale);
      }, [theme, locale]);

      return (
        <MemoryRouter>
          <div
            className="min-h-screen bg-canvas p-4 text-ink"
            dir={locale === "ur" ? "rtl" : "ltr"}
          >
            <Story />
          </div>
        </MemoryRouter>
      );
    },
  ],
};

export default preview;
