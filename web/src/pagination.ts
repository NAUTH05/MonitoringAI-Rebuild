interface CameraSummary {
  id: string;
  name: string;
  area: string;
}

export function cameraPage<T extends CameraSummary>(
  cameras: T[],
  order: string[],
  search: string,
  requested: number,
  pageSize: number,
) {
  const positions = new Map(order.map((id, index) => [id, index]));
  const sorted = [...cameras]
    .sort(
      (a, b) =>
        (positions.get(a.id) ?? Infinity) - (positions.get(b.id) ?? Infinity),
    )
    .filter((c) =>
      (c.id + " " + c.name + " " + c.area)
        .toLowerCase()
        .includes(search.toLowerCase()),
    );
  const size =
    Number.isFinite(pageSize) && pageSize >= 1 ? Math.floor(pageSize) : 4;
  const pages = Math.max(1, Math.ceil(sorted.length / size));
  const page = Math.min(
    pages,
    Math.max(1, Number.isFinite(requested) ? Math.floor(requested) : 1),
  );
  return {
    sorted,
    pages,
    page,
    shown: sorted.slice((page - 1) * size, page * size),
  };
}
