/** A helpful guess from 0 (too short) to 4 (strong). The server decides with its own rules. */
export function strength(password: string): 0 | 1 | 2 | 3 | 4 {
  if (password.length < 12) return 0;
  const different = new Set(password.toLowerCase()).size;
  if (different < 5) return 1;
  const kinds = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((kind) => kind.test(password)).length;
  const points = password.length + different / 2 + kinds * 2;
  return points >= 34 ? 4 : points >= 26 ? 3 : points >= 21 ? 2 : 1;
}
