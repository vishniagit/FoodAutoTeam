import { useEffect, useState, type ReactNode, type Ref } from "react";
import { useInfiniteQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { result } from "../../shell/model";
import {
  Badge,
  Button,
  Card,
  FilterChip,
  Input,
  Select,
  Skeleton,
} from "../../ui/primitives";
import { Photo } from "../products/shared";
import { imagesCopy as t } from "./images-copy";
import {
  productQuery,
  type EditorProduct,
  type ProductFilter,
} from "./images-model";
import { projectAge } from "./project-age";

const FILTERS: { value: ProductFilter; label: string }[] = [
  { value: "all", label: t.filterAll },
  { value: "without", label: t.filterWithout },
  { value: "recent", label: t.filterRecent },
];

/** E26: product grid with photo, status and filters; picking a product opens its panel. */
export default function ProductPicker({
  onPick,
  searchRef,
  title = t.pickerTitle,
  subtitle = t.startHint,
  notice,
  className = "",
}: {
  onPick: (product: EditorProduct) => void;
  /** Wraps the search field: callers focus `searchRef.current.querySelector("input")`. */
  searchRef?: Ref<HTMLDivElement>;
  title?: string;
  subtitle?: string;
  notice?: ReactNode;
  className?: string;
}) {
  const [text, setText] = useState(""),
    [q, setQ] = useState(""),
    [filter, setFilter] = useState<ProductFilter>("all"),
    [category, setCategory] = useState("all");
  useEffect(() => {
    const timer = window.setTimeout(() => setQ(text.trim()), 300);
    return () => clearTimeout(timer);
  }, [text]);
  const products = useInfiniteQuery({
    queryKey: ["platform", "editor", "picker", q, filter, category],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam, signal }) =>
      result(
        api.GET("/v3/editor/products", {
          params: {
            query: {
              q,
              ...productQuery(filter, category),
              limit: 12,
              cursor: pageParam,
            },
          },
          signal,
        }),
      ),
    getNextPageParam: (page) => page.next_cursor ?? undefined,
    staleTime: 30_000,
  });
  const items = products.data?.pages.flatMap((page) => page.items) ?? [];
  const categories = products.data?.pages[0]?.categories ?? [];
  const filtered = !!q || filter !== "all" || category !== "all";
  const reset = () => {
    setText("");
    setQ("");
    setFilter("all");
    setCategory("all");
  };
  return (
    <Card
      title={title}
      subtitle={subtitle}
      className={`e26-card e26-picker ${className}`}
    >
      <div className="e26-body">
        {notice}
        <div className="e26-picker-tools">
          <div className="e26-picker-search" ref={searchRef}>
            <Input
              label={t.pickerSearch}
              type="search"
              value={text}
              onChange={(event) => setText(event.target.value)}
              maxLength={120}
            />
          </div>
          <div className="e26-picker-category">
            <Select
              label={t.category}
              value={category}
              onChange={setCategory}
              options={[
                { value: "all", label: t.allCategories },
                ...categories.map((value) => ({ value, label: value })),
              ]}
            />
          </div>
        </div>
        <div className="e26-chips" role="group" aria-label={t.filters}>
          {FILTERS.map((item) => (
            <FilterChip
              key={item.value}
              active={filter === item.value}
              onClick={() => setFilter(item.value)}
            >
              {item.label}
            </FilterChip>
          ))}
        </div>
        {products.isPending ? (
          <Skeleton rows={3} />
        ) : products.error ? (
          <p role="alert" className="e26-line">
            <span>{products.error.message}</span>
            <Button size="compact" onClick={() => void products.refetch()}>
              {t.retry}
            </Button>
          </p>
        ) : !items.length ? (
          <p role="status" className="e26-line">
            <span>{t.noProducts}</span>
            {filtered && (
              <Button size="compact" onClick={reset}>
                {t.resetFilters}
              </Button>
            )}
          </p>
        ) : (
          <ul className="e26-products" aria-label={title}>
            {items.map((product) => (
              <li key={product.id}>
                <button
                  type="button"
                  className="e26-product"
                  aria-label={t.openProduct(product.name)}
                  onClick={() => onPick(product)}
                >
                  <span className="e26-product-photo">
                    <Photo product={product} large />
                  </span>
                  <strong className="e26-clamp" title={product.name}>
                    {product.name}
                  </strong>
                  <span className="e26-meta" title={product.category ?? ""}>
                    {product.code}
                  </span>
                  <span className="e26-product-status">
                    {(product.images ?? 0) > 0 ? (
                      <Badge tone="success">
                        {t.inProduct(product.images ?? 0)}
                      </Badge>
                    ) : (
                      <Badge tone="warning">{t.needs}</Badge>
                    )}
                    <span className="e26-meta">
                      {product.last_image_at
                        ? `${t.generated} ${projectAge(product.last_image_at)}`
                        : t.noGeneration}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {products.hasNextPage && (
          <div className="e26-more">
            <Button
              busy={products.isFetchingNextPage}
              disabled={products.isFetchingNextPage}
              onClick={() => void products.fetchNextPage()}
            >
              {t.more}
            </Button>
          </div>
        )}
      </div>
    </Card>
  );
}
