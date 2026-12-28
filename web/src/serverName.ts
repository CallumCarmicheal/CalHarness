/** What this server is called: its title for whoever signed in, or the public one. `Gate` learns it before anything is drawn. */
let name = "CalHarness";

export const serverName = () => name;

export function setServerName(next: string): void {
    name = next;
}
