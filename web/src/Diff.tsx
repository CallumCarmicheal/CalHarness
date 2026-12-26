/** What changes in a file. The sign is in the text too, so colour is not all there is. */
export function Diff({ text }: { text: string }) {
  if (!text) return <p className="hint">Only white space at the end of the lines changes.</p>;
  return (
    <pre className="diff" tabIndex={0} aria-label="What changes">
      {text.split("\n").map((line, i) => {
        const at = /^@@ -(\d+)(?:,(\d+))? \+(\d+)/.exec(line);
        // Nothing came before in a new file, so where it starts says nothing.
        if (at) return at[1] === "0" && at[2] === "0" ? null : <span key={i} className="at">Line {at[3]}</span>;
        return <span key={i} className={line[0] === "+" ? "added" : line[0] === "-" ? "gone" : undefined}>{line || " "}</span>;
      })}
    </pre>
  );
}

/** How many lines came and went. */
export function Changed({ diff }: { diff: string }) {
  const lines = diff.split("\n"), count = (sign: string) => lines.filter((l) => l[0] === sign).length;
  return <span className="line-counts"><span className="added" aria-label={`${count("+")} added`}>+{count("+")}</span> <span className="gone" aria-label={`${count("-")} removed`}>−{count("-")}</span></span>;
}
