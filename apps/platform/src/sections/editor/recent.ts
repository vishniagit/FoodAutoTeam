type Recent = { id: string; sku: string; title: string };
const key = (owner: string) => `slimteam:editor:recent:${owner}`;
export function readRecentProjects(owner: string): Recent[] {
  try {
    const items: unknown = JSON.parse(localStorage.getItem(key(owner)) || "[]");
    return Array.isArray(items)
      ? items
          .filter(
            (p): p is Recent =>
              !!p &&
              typeof p.id === "string" &&
              typeof p.sku === "string" &&
              typeof p.title === "string",
          )
          .slice(0, 5)
      : [];
  } catch {
    return [];
  }
}
export function rememberProjects(
  owner: string,
  sku: string,
  projects: { id: string; title: string }[],
) {
  const next = [
    ...projects.map((project) => ({
      id: project.id,
      title: project.title,
      sku,
    })),
    ...readRecentProjects(owner),
  ];
  try {
    localStorage.setItem(
      key(owner),
      JSON.stringify(
        next
          .filter(
            (p, index) =>
              next.findIndex((other) => other.id === p.id) === index,
          )
          .slice(0, 5),
      ),
    );
  } catch {
    /* Private browsing keeps the editor usable. */
  }
}
