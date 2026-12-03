export function memoPreview(memo: string) {
  const characters = Array.from(memo.trim());
  return characters.length > 30 ? characters.slice(0, 29).join("") + "…" : characters.join("");
}
