/** Preserve business IDs, while giving repeated SKU/marketplace rows unique UI keys. */
export function tableRowKeys(rows: readonly unknown[]): string[] {
  const ids = rows.map(row => {
    const id = row && typeof row === "object" ? (row as {id?: unknown}).id : undefined;
    return typeof id === "string" || typeof id === "number" ? String(id) : undefined;
  });
  const counts = new Map<string, number>();
  for (const id of ids) if (id !== undefined) counts.set(id, (counts.get(id) ?? 0) + 1);
  const reserved = new Set(ids.filter((id): id is string => id !== undefined));
  return ids.map((id, index) => {
    if (id !== undefined && counts.get(id) === 1) return id;
    let key = id === undefined ? String(index) : JSON.stringify(["row", id, index]);
    while (reserved.has(key)) key = `_${key}`;
    reserved.add(key);
    return key;
  });
}
