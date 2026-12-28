/**
 * Returns the index of the last item whose top edge has scrolled past `threshold`.
 */
export function getActiveSectionIndex(tops: number[], threshold: number): number {
  let active = 0;
  for (let i = 0; i < tops.length; i++) {
    if (tops[i] <= threshold) active = i;
  }
  return active;
}
