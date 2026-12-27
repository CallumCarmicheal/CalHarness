/** What CalHarness put into the address when it opened this page, such as #setup=… It is a secret, so it does not stay there. */
export function fromAddress(name: string): string {
  const found = globalThis.location?.hash.match(new RegExp(`^#${name}=([\\w-]+)$`))?.[1] ?? "";
  if (found) history.replaceState(null, "", location.pathname);
  return found;
}
