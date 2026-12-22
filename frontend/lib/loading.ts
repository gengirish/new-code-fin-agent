/**
 * Counts only render once the fetch has resolved (QA D7): while loading the
 * caller shows a skeleton, on failure an error state, never a "0".
 */
type QueryLike = { isSuccess: boolean };

export function countLabel(
  query: QueryLike,
  count: number,
  singular: string,
  plural: string,
): string | null {
  if (!query.isSuccess) return null;
  return `${count} ${count === 1 ? singular : plural}`;
}
