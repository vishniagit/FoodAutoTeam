import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { FeedbackWorkflow } from "./FeedbackWorkflow";
import { f } from "./copy";

afterEach(cleanup);

it("reflects selection and draft progress without triggering publication", () => {
  const { container, rerender } = render(<FeedbackWorkflow selected={0} missing={0} />);
  const step = () => container.querySelector('[aria-current="step"]')?.textContent;
  expect(step()).toContain("Выберите обращения");
  rerender(<FeedbackWorkflow selected={3} missing={2} />);
  expect(step()).toContain("Подготовьте ответы");
  expect(container.querySelectorAll('[data-state="complete"]')).toHaveLength(1);
  rerender(<FeedbackWorkflow selected={3} missing={0} />);
  expect(step()).toContain("Проверьте и отправьте");
  expect(container.querySelectorAll('[data-state="complete"]')).toHaveLength(2);
  expect(screen.getByText(f.batchLimit)).toBeTruthy();
  expect(container.querySelector("details a")?.getAttribute("href")).toBe("/help?section=feedback#feedback-feed");
  expect(screen.queryByRole("button")).toBeNull();
});
