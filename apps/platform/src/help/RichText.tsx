import type { ReactNode } from "react";
import { useExperience } from "../experience/context";

export function InstructionLink({
  href,
  children,
  className,
}: {
  href: string;
  children: ReactNode;
  className?: string;
}) {
  const experience = useExperience();
  const article = href === "/help" || href.startsWith("/help?");
  const chapter = href.startsWith("/settings?tab=guide#guide-");
  // Work screens can read deep-link parameters at mount. A normal link commits
  // the complete address before those screens initialise their filters.
  return (
    <a
      href={href}
      className={className}
      onClick={(event) => {
        if (
          (!article && !chapter) ||
          !experience ||
          event.button !== 0 ||
          event.metaKey ||
          event.ctrlKey ||
          event.shiftKey ||
          event.altKey
        )
          return;
        event.preventDefault();
        experience.go(href);
      }}
    >
      {children}
    </a>
  );
}

export function RichText({ text }: { text: string }) {
  return text
    .split(/(\*\*[^*]+\*\*|\[[^\]]+\]\(\/[^\s)]*\))/g)
    .map((part, index) => {
      if (part.startsWith("**") && part.endsWith("**"))
        return <strong key={index}>{part.slice(2, -2)}</strong>;
      const link = /^\[([^\]]+)\]\((\/[^\s)]*)\)$/.exec(part);
      return link ? (
        <InstructionLink key={index} href={link[2]}>
          {link[1]}
        </InstructionLink>
      ) : (
        part
      );
    });
}
