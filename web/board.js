// The HTTP snapshot is authoritative even when multiple refreshes overlap.
export function followBoard(fetchBoard, render) {
  let current = -1;
  async function refresh(minimum = 0) {
    const snapshot = await fetchBoard();
    if (snapshot.revision < minimum) throw Error("snapshot behind commit");
    if (snapshot.revision > current) {
      current = snapshot.revision;
      render(snapshot);
    }
  }
  return {
    reconnect: () => refresh(),
    changed: ({revision}) => Number.isSafeInteger(revision) && revision > current
      ? refresh(revision) : Promise.resolve()
  };
}
