/** What changes in a file. The sign is in the text too, so colour is not all there is. */
export function Diff({ text }: { text: string }) {
  if (!text) return <p className="hint">Only white space at the end of the lines changes.</p>;
  return (
    <pre className="diff" tabIndex={0} aria-label="What changes">
      {text.split("\n").map((line, i) => <span key={i} className={line.startsWith("@@") ? "at" : line[0] === "+" ? "added" : line[0] === "-" ? "gone" : undefined}>{line || " "}</span>)}
    </pre>
  );
}
