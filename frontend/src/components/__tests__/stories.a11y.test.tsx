import { render } from "@testing-library/react";
import { composeStories } from "@storybook/react";
import axe from "axe-core";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import * as appShellStories from "../layout/AppShell.stories";
import * as chartsStories from "../ui/ChartsAndTable.stories";
import * as domainStories from "../ui/OverlaysAndDomain.stories";
import * as primitiveStories from "../ui/Primitives.stories";

const composedPrimitives = Object.entries(composeStories(primitiveStories));
const composedDomain = Object.entries(composeStories(domainStories));
const composedCharts = Object.entries(composeStories(chartsStories));
const composedShell = Object.entries(composeStories(appShellStories));

describe("Storybook stories accessibility gate (axe-core)", () => {
  it.each([
    ...composedPrimitives.map(([name, Story]) => [`Primitives/${name}`, Story] as const),
    ...composedDomain.map(([name, Story]) => [`OverlaysAndDomain/${name}`, Story] as const),
    ...composedCharts.map(([name, Story]) => [`ChartsAndTable/${name}`, Story] as const),
  ])("%s has zero axe accessibility violations", async (_label, Story) => {
    const { container } = render(
      <MemoryRouter>
        <main>
          <Story />
        </main>
      </MemoryRouter>
    );
    const results = await axe.run(container, {
      rules: {
        "color-contrast": { enabled: false },
      },
    });
    expect(results.violations).toEqual([]);
  });

  it.each(composedShell.map(([name, Story]) => [`AppShell/${name}`, Story] as const))(
    "%s has zero axe accessibility violations",
    async (_label, Story) => {
      const { container } = render(
        <MemoryRouter>
          <Story />
        </MemoryRouter>
      );
      const results = await axe.run(container, {
        rules: {
          "color-contrast": { enabled: false },
        },
      });
      expect(results.violations).toEqual([]);
    }
  );
});
