import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { it, expect, vi, type Mock } from "vitest";
import PersonRoles from "./PersonRoles";
import type { Person } from "./model";
vi.mock("../../api/client", () => ({ api: { GET: vi.fn(), PUT: vi.fn() } }));
import { api } from "../../api/client";
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);
it("сохраняет выбранную собственную роль, убрав исходную", async () => {
  (api.GET as unknown as Mock).mockResolvedValue({
    response: new Response(),
    data: {
      roles: [
        { code: "designer", label: "Дизайнер", builtin: true },
        {
          code: "custom_assistant",
          label: "Ассистент",
          base_label: "Руководитель",
          builtin: false,
        },
      ],
    },
  } as never);
  (api.PUT as unknown as Mock).mockResolvedValue({
    response: new Response(),
    data: { data: { version: 2 } },
  } as never);
  const person = { id: "assistant", roles: ["designer"], version: 1 } as Person;
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  function Form() {
    const [roles, setRoles] = useState(person.roles);
    return (
      <PersonRoles
        person={person}
        roles={roles}
        changed={setRoles}
        saved={() => {}}
      />
    );
  }
  render(
    <QueryClientProvider client={client}>
      <Form />
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  await user.click(await screen.findByRole("checkbox", { name: "Дизайнер" }));
  await user.click(
    screen.getByRole("checkbox", {
      name: "Ассистент (на основе: Руководитель)",
    }),
  );
  await user.click(screen.getByRole("button", { name: "Сохранить роли" }));
  expect(api.PUT).toHaveBeenCalledWith(
    "/v3/team/people/{identity}/roles",
    expect.objectContaining({
      body: { roles: ["custom_assistant"], version: 1 },
    }),
  );
});
