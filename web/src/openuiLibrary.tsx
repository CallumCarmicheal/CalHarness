import { useState } from "react";
import { defineComponent, type ComponentRenderProps } from "@openuidev/react-lang";
import { ScrollableTable, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@openuidev/react-ui";
import { openuiChatLibrary } from "@openuidev/react-ui/genui-lib";
import { Code } from "./Code";
import { IconButton } from "./ui";

const PAGE = 10;
const NUMBER = /^[\s$€£¥+\-–]*\d[\d\s.,]*(?:%|[a-z]{1,3}|[€£¥])?$/i;
type Column = { label: string; data: unknown[]; right: boolean };

/** The stock table ignores a column's "number" type. This one lines numbers up on the right. */
function Table({ props, renderNode }: ComponentRenderProps<any>) {
  const [wanted, setPage] = useState(0);
  const columns: Column[] = (props.columns ?? []).filter((c: any) => c?.props).map((c: any) => {
    const data = Array.isArray(c.props.data) ? c.props.data : c.props.data == null ? [] : [c.props.data];
    const right = c.props.type === "number"
      || (!c.props.type && data.length > 0 && data.every((v: unknown) => typeof v === "number" || (typeof v === "string" && NUMBER.test(v))));
    return { label: c.props.label ?? "", data, right };
  });
  if (!columns.length) return null;
  const rows = Math.max(...columns.map((c) => c.data.length));
  const pages = Math.max(1, Math.ceil(rows / PAGE));
  const page = Math.min(wanted, pages - 1);
  const align = (c: Column) => (c.right ? { align: "right" as const, className: "number" } : {});
  return (
    <div>
      <ScrollableTable>
        <TableHeader><TableRow>{columns.map((c, i) => <TableHead key={i} {...align(c)}>{c.label}</TableHead>)}</TableRow></TableHeader>
        <TableBody>
          {Array.from({ length: Math.min(PAGE, rows - page * PAGE) }, (_, i) => page * PAGE + i).map((row) => (
            <TableRow key={row}>
              {columns.map((c, i) => {
                const cell = c.data[row];
                return <TableCell key={i} {...align(c)}>{typeof cell === "object" && cell !== null ? renderNode(cell) : String(cell ?? "")}</TableCell>;
              })}
            </TableRow>
          ))}
        </TableBody>
      </ScrollableTable>
      {pages > 1 && (
        <div className="pager">
          <IconButton icon="left" label="Previous page" disabled={page === 0} onClick={() => setPage(page - 1)} />
          {page + 1}/{pages}
          <IconButton icon="right" label="Next page" disabled={page === pages - 1} onClick={() => setPage(page + 1)} />
        </div>
      )}
    </div>
  );
}

const { Table: stock, CodeBlock: stockCode } = openuiChatLibrary.components;
export const library = openuiChatLibrary.extend({
  components: { override: [defineComponent({ name: stock.name, props: stock.props, description: stock.description, component: Table }),
    // The stock one brings its own dark colours.
    defineComponent({ name: stockCode.name, props: stockCode.props, description: stockCode.description,
      component: ({ props }: ComponentRenderProps<any>) => <Code code={String(props.codeString ?? "")} label={String(props.language ?? "")} /> }),
  ] },
});
