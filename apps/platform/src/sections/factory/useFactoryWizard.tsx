import { useEffect, useRef, useState } from "react";
import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { api } from "../../api/client";
import { type Me } from "../../shell/model";
import { result } from "./request";
import { f } from "./copy";
import { mergeAI, providers, restore, type Form, type Job, type Product, type Provider, type Validation } from "./model";

export function useFactoryWizard({
  product,
  me,
  canConfirm,
  select,
  initialStep = 0,
}: {
  product: Product;
  me: Me;
  canConfirm: boolean;
  select: (sku: string) => void;
  initialStep?: number;
}) {
  const client = useQueryClient();
  const storageKey = `p10a:${me.id}:${product.id}`;
  const [saved] = useState(() => {
    try {
      return restore(sessionStorage.getItem(storageKey), product);
    } catch {
      return restore(null, product);
    }
  });
  const [forms, setForms] = useState(saved.forms);
  const [dirty, setDirty] = useState(saved.dirty);
  const [selected, setSelected] = useState<Provider[]>(saved.selected);
  const currentFormState = JSON.stringify({ forms, selected });
  const currentFormRef = useRef(currentFormState);
  currentFormRef.current = currentFormState;
  const [provider, setProvider] = useState<Provider>(() => {
    const requested = new URLSearchParams(location.search).get(
      "provider",
    ) as Provider;
    return providers.includes(requested)
      ? requested
      : (saved.selected[0] ?? "wb");
  });
  const [step, setStep] = useState(() => Math.max(0, Math.min(4, initialStep)));
  const [categorySearch, setCategorySearch] = useState("");
  const [checked, setChecked] = useState(false);
  const [validations, setValidations] = useState<
    Partial<Record<Provider, Validation>>
  >({});
  const [job, setJob] = useState<{
    job: Job;
    provider: Provider;
    category: string;
  } | null>(null);
  const form = forms[provider];
  const exports = useQuery({
    queryKey: ["platform", "editor", "media", product.id],
    queryFn: () =>
      result(
        api.GET("/v3/editor/media/{sku_id}", {
          params: { path: { sku_id: product.id } },
        }),
      ),
    staleTime: 0,
  });
  const canWrite =
    me.permissions.includes("content.write") &&
    me.permissions.includes("mp_actions.write");
  const valid =
    selected.length > 0 && selected.every((p) => validations[p]?.valid);
  useEffect(() => {
    try {
      sessionStorage.setItem(
        storageKey,
        JSON.stringify({ forms, dirty, selected }),
      );
    } catch {
      /* Storage can be unavailable in a private browser. */
    }
  }, [storageKey, forms, dirty, selected]);
  function patch(value: Partial<Form>, fields = Object.keys(value)) {
    setForms((old) => ({ ...old, [provider]: { ...old[provider], ...value } }));
    setDirty((old) => ({
      ...old,
      [provider]: {
        ...old[provider],
        ...Object.fromEntries(fields.map((k) => [k, true])),
      },
    }));
    setValidations({});
    setChecked(false);
    prepare.reset();
    batch.reset();
  }
  const categories = useQuery({
    queryKey: ["platform", "factory", "categories", provider, categorySearch],
    queryFn: () =>
      result(
        api.GET("/v3/factory/categories", {
          params: { query: { provider, q: categorySearch } },
        }),
      ),
    staleTime: 60_000,
  });
  const categoryQueries = useQueries({
    queries: providers.map((p) => ({
      queryKey: ["platform", "factory", "category", p, forms[p].category_id],
      enabled: Boolean(forms[p].category_id) && selected.includes(p),
      queryFn: () =>
        result(
          api.GET("/v3/factory/categories/{category_id}", {
            params: {
              path: { category_id: forms[p].category_id },
              query: { provider: p },
            },
          }),
        ),
      staleTime: 60_000,
      // Characteristics arrive from the marketplace in the background.
      refetchInterval: (query: { state: { data?: { loading?: boolean } } }) =>
        query.state.data?.loading ? 60_000 : false,
    })),
  });
  const category = categoryQueries[providers.indexOf(provider)];
  const requested = useRef(new Set<string>());
  const loadCategory = useMutation({
    mutationFn: ({ p, id }: { p: Provider; id: string }) =>
      result(
        api.POST("/v3/factory/categories/{category_id}/load", {
          params: { path: { category_id: id }, query: { provider: p } },
        }),
      ),
    onSuccess: (data, { p, id }) =>
      client.setQueryData(["platform", "factory", "category", p, id], data),
  });
  const { mutate: requestCategory } = loadCategory;
  useEffect(() => {
    // Picking a category whose characteristics are not loaded yet asks the
    // worker for them once; nothing is sent to the cabinet.
    if (!canWrite) return;
    providers.forEach((p, index) => {
      const data = categoryQueries[index].data;
      const key = p + ":" + (data?.id ?? "");
      if (!data?.can_load || requested.current.has(key)) return;
      requested.current.add(key);
      requestCategory({ p, id: data.id });
    });
  }, [canWrite, categoryQueries, requestCategory]);
  const [aiStarted, setAiStarted] = useState<number | null>(null);
  const ai = useMutation({
    mutationFn: async (categoryOnly: boolean) => {
      const target = { provider, category: form.category_id };
      const value = await result(
        api.POST(
          categoryOnly
            ? "/v3/factory/products/{sku}/category"
            : "/v3/factory/products/{sku}/content",
          {
            params: { path: { sku: product.id } },
            body: {
              provider,
              category_id: form.category_id,
              request_key: crypto.randomUUID(),
            },
          },
        ),
      );
      return { job: value, ...target };
    },
    onSuccess: (value) => {
      setJob(value);
      setAiStarted(Date.now());
    },
  });
  const status = useQuery({
    queryKey: ["platform", "factory", "job", job?.job.id],
    enabled: Boolean(job),
    queryFn: () =>
      result(
        api.GET("/v3/factory/jobs/{job_id}", {
          params: { path: { job_id: job!.job.id } },
        }),
      ),
    refetchInterval: (query) =>
      ["queued", "running"].includes(query.state.data?.status ?? "queued")
        ? 2000
        : false,
  });
  const latest = status.data ?? job?.job;
  const check = useMutation({
    mutationFn: async () => {
      const snapshot = currentFormRef.current;
      const rows = await Promise.all(
        selected.map(
          async (p) =>
            [
              p,
              await result(
                api.POST("/v3/factory/products/{sku}/validate", {
                  params: { path: { sku: product.id } },
                  body: forms[p],
                }),
              ),
            ] as const,
        ),
      );
      if (snapshot !== currentFormRef.current) throw new Error(f.invalid);
      setValidations(Object.fromEntries(rows));
      return rows;
    },
  });
  const prepare = useMutation({
    mutationFn: async () => {
      // Revalidate against current local snapshots before sending any draft.
      const rows = await check.mutateAsync();
      if (!rows.every(([, v]) => v.valid && v.draft))
        throw new Error(f.invalid);
      const items = rows.flatMap(([, v]) => [
        v.draft!,
        ...(v.media_draft ? [v.media_draft] : []),
      ]);
      return result(api.POST("/v3/actions", { body: { items } }));
    },
    onSuccess: () => {
      sessionStorage.removeItem(storageKey);
      void client.invalidateQueries({
        queryKey: ["platform", "factory", "queue"],
      });
    },
  });
  const batch = useMutation({
    mutationFn: () =>
      result(
        api.POST("/v3/actions/batches/{batch_id}/confirm", {
          params: { path: { batch_id: prepare.data!.batch_id! } },
          body: {
            versions: Object.fromEntries(
              prepare.data!.items.map((a) => [a.id, a.version]),
            ),
          },
        }),
      ),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["platform", "factory"] });
    },
  });
  const pending =
    ai.isPending || (latest && ["queued", "running"].includes(latest.status));
  const errors = validations[provider]?.errors ?? [];
  const hint = (field: string) =>
    errors
      .filter((e) => e.field === field)
      .map((e) => e.message)
      .join(" · ") || undefined;
  const chooseCategory = (id: string) => {
    patch({ category_id: id, attributes: {} });
    setJob(null);
  };
  function apply() {
    if (
      !latest?.result ||
      !job ||
      job.provider !== provider ||
      job.category !== (form.category_id ?? "")
    )
      return;
    if (latest.task_code === "card_category") {
      if (
        !dirty[provider]?.category_id &&
        typeof latest.result.category_id === "string"
      )
        chooseCategory(latest.result.category_id);
    } else {
      setForms((old) => ({
        ...old,
        [provider]: mergeAI(
          old[provider],
          latest.result!,
          dirty[provider] ?? {},
        ),
      }));
      setValidations({});
      setChecked(false);
    }
    setJob(null);
  }
  return {
    product,
    canConfirm,
    select,
    storageKey,
    forms,
    setForms,
    dirty,
    setDirty,
    selected,
    setSelected,
    provider,
    setProvider,
    step,
    setStep,
    categorySearch,
    setCategorySearch,
    checked,
    setChecked,
    validations,
    setValidations,
    job,
    setJob,
    form,
    exports,
    canWrite,
    valid,
    patch,
    categories,
    categoryQueries,
    category,
    aiStarted,
    ai,
    status,
    latest,
    check,
    prepare,
    batch,
    pending,
    hint,
    chooseCategory,
    apply,
  };
}
