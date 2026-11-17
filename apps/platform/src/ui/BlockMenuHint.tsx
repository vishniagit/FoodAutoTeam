import { useContext, type ReactElement } from "react";
import * as Tooltip from "@radix-ui/react-tooltip";
import { BlockScope } from "./BlockMenu-model";
import { catalogBlock, metricBlock } from "../experience/block-catalog";
import { useScreenAddress } from "../experience/address";
export function BlockMenuHint({
  children,
  title,
}: {
  children: ReactElement;
  title?: string;
}) {
  const scope = useContext(BlockScope),
    address = useScreenAddress();
  const base = scope.block ?? catalogBlock(address, "card", title);
  const block = base && title ? metricBlock(base, title) : base;
  if (!block) return children;
  return (
    <Tooltip.Provider delayDuration={600}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>{children}</Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content
            className="tooltip block-menu-tooltip"
            sideOffset={6}
          >
            {block.what.split("\n")[0]}
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}
