import { Children, Fragment, isValidElement, type ReactNode } from "react";
import { ContextMenu, ContextMenuButton, type ContextAction } from "./ContextMenu";
function flatten(nodes: ReactNode): ReactNode[] {
  return Children.toArray(nodes).flatMap(node => isValidElement<{children?: ReactNode}>(node) && node.type === Fragment ? flatten(node.props.children) : [node]);
}
/** The same financial cells and actions, with labels instead of a frozen phone column. */
export function TableCards({caption, headings, children}: {caption: string; headings: string[]; children: ReactNode}) {
  return <div className="data-cards" role="list" aria-label={caption}>
    {flatten(children).map((row, index) => {
      if (!isValidElement<{children?: ReactNode; "aria-hidden"?: boolean; "data-total"?: string; actions?: ContextAction[]; label?: string}>(row) || row.props["aria-hidden"]) return null;
      const content = <div className="data-card" role="listitem" key={row.key ?? index} data-total={row.props["data-total"]}>
        <dl>{flatten(row.props.children).map((cell, i) => isValidElement<{children?: ReactNode; className?: string; title?: string}>(cell) ? <div key={cell.key ?? i} className={cell.props.className}>
          <dt>{headings[i]}</dt><dd title={cell.props.title}>{cell.props.children}</dd>
        </div> : null)}</dl>
        {row.props.actions && <ContextMenuButton/>}
      </div>;
      return row.props.actions ? <ContextMenu key={row.key ?? index} label={row.props.label ?? caption} actions={row.props.actions}>{content}</ContextMenu> : content;
    })}
  </div>;
}
