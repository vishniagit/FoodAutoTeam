import { p27 } from "../../i18n/p27";

export async function copyPrivateText(value: string): Promise<string> {
  try {
    await navigator.clipboard.writeText(value);
    return p27.copied;
  } catch {
    return p27.copyFailed;
  }
}
