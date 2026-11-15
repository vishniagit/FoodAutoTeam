import { afterEach, expect, it, vi } from "vitest";
type Option = {
  animation?: boolean;
  animationDuration?: number;
  animationDurationUpdate?: number;
  series?: {
    id?: string;
    animation?: boolean;
    data?: number[];
    color?: string;
  }[];
};
const mock = vi.hoisted(() => ({
  preprocess: undefined as ((option: Option) => void) | undefined,
  get: vi.fn(),
}));
vi.mock("echarts/core", () => ({
  registerPreprocessor: (preprocess: (option: Option) => void) => {
    mock.preprocess = preprocess;
  },
  getInstanceByDom: mock.get,
}));
import { setChartMotionPolicy } from "./chart-motion";
afterEach(() => {
  document.body.replaceChildren();
  setChartMotionPolicy(false);
  vi.clearAllMocks();
});
it("disables newly loaded chart animations while preserving P19's data and colours", () => {
  setChartMotionPolicy(true);
  const option: Option = {
    animation: true,
    series: [{ id: "wb", animation: true, data: [1, 2], color: "var(--wb)" }],
  };
  mock.preprocess!(option);
  expect(option.animation).toBe(false);
  expect(option.series?.[0]).toMatchObject({
    id: "wb",
    animation: false,
    data: [1, 2],
    color: "var(--wb)",
  });
  expect(option.animationDurationUpdate).toBe(0);
});
it("finishes an existing animation immediately and restores motion when the preference is cleared", () => {
  const element = document.createElement("div");
  element.setAttribute("_echarts_instance_", "test");
  document.body.append(element);
  const stop = vi.fn(),
    setOption = vi.fn();
  mock.get.mockReturnValue({
    isDisposed: () => false,
    getZr: () => ({
      storage: { getDisplayList: () => [{ stopAnimation: stop }] },
    }),
    getOption: () => ({ series: [{ id: "wb" }] }),
    setOption,
  });
  setChartMotionPolicy(true);
  expect(stop).toHaveBeenCalledWith(undefined, true);
  expect(setOption.mock.calls.at(-1)?.[0]).toMatchObject({
    animation: false,
    series: [{ id: "wb", animation: false }],
  });
  setChartMotionPolicy(false);
  expect(setOption.mock.calls.at(-1)?.[0]).toMatchObject({
    animation: true,
    series: [{ id: "wb", animation: true }],
  });
});
