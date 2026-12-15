export function validMove(event, project) {
  const id = value => typeof value === "string" && /^[\w.-]{1,128}$/.test(value);
  return !!event && Object.keys(event).length === 9 &&
    event.version === 1 && event.source === "witchup-hub" &&
    id(event.event_id) && id(event.card) && id(event.project) && event.project === project &&
    id(event.column) && Number.isSafeInteger(event.position) && event.position >= 0 &&
    Number.isSafeInteger(event.revision) && event.revision > 0 &&
    typeof event.committed_at === "string" && event.committed_at.endsWith("Z") &&
    Number.isFinite(Date.parse(event.committed_at));
}

// The HTTP snapshot is authoritative even when multiple refreshes overlap.
export function followBoard(fetchBoard, render) {
  let current = -1;
  async function refresh(minimum = 0) {
    const snapshot = await fetchBoard();
    if (!Number.isSafeInteger(snapshot.revision) || snapshot.revision < minimum)
      throw Error("snapshot behind commit");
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
