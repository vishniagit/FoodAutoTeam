import { colors, template, type Asset, type Document } from "./model";

function lines(text: string, width: number, size: number) {
  const limit = Math.floor(width / (size * 0.55));
  return text.split("\n").flatMap((line) => {
    const rows = [""];
    for (const word of line.split(" ")) {
      const last = rows.length - 1;
      if (rows[last] && rows[last].length + word.length + 1 > limit)
        rows.push(word);
      else rows[last] += (rows[last] ? " " : "") + word;
    }
    return rows;
  });
}

export default function TemplatePreview({
  name,
  title,
  photo,
}: {
  name: NonNullable<Document["template"]>;
  title: string;
  photo?: Asset;
}) {
  const doc = template(name, title);
  return (
    <svg className="p10b-template-preview" viewBox="0 0 900 1200" aria-hidden>
      <rect width={900} height={1200} fill={doc.background} />
      {doc.layers.map((layer, index) =>
        layer.kind === "shape" ? (
          <rect
            key={index}
            x={layer.x}
            y={layer.y}
            width={layer.width}
            height={layer.height}
            rx={24}
            fill={layer.fill}
          />
        ) : layer.kind === "badge" ? (
          <g key={index}>
            <rect
              x={layer.x}
              y={layer.y}
              width={layer.width}
              height={layer.height}
              rx={24}
              fill={layer.fill}
            />
            <text
              x={layer.x + layer.width / 2}
              y={layer.y + layer.height / 2}
              dominantBaseline="central"
              textAnchor="middle"
              fontSize={layer.font_size}
              fill={colors.paper}
            >
              {layer.text}
            </text>
          </g>
        ) : (
          <text key={index} fill={layer.fill} fontSize={layer.font_size}>
            {lines(layer.text ?? "", layer.width, layer.font_size ?? 32)
              .slice(
                0,
                Math.max(
                  1,
                  Math.floor(layer.height / ((layer.font_size ?? 32) * 1.18)),
                ),
              )
              .map((line, row) => (
                <tspan
                  key={row}
                  x={layer.x}
                  y={layer.y + (row + 1) * (layer.font_size ?? 32) * 1.18}
                >
                  {line}
                </tspan>
              ))}
          </text>
        ),
      )}
      {photo && (
        <image
          href={photo.image_url}
          x={150}
          y={360}
          width={600}
          height={630}
          preserveAspectRatio="xMidYMid meet"
        />
      )}
    </svg>
  );
}
