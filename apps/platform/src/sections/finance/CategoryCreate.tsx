import { FormSection } from "../../ui/primitives";
import { useState } from "react";
import { api } from "../../api/client";
import { Input, Select, Button } from "../../ui/primitives";
import { categoryCopy as c } from "./f2Copy";
import { f } from "./copy";
import { response } from "./model";
import { useWrite, Failure } from "./shared";
export default function CategoryCreate() {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [target, setTarget] = useState<
    "sales" | "other_income" | "cogs" | "company_opex"
  >("sales");
  const save = useWrite(
    () =>
      response(
        api.POST("/v3/finance/categories", {
          body: {
            code,
            name,
            pnl_code: target,
            kind:
              target === "cogs"
                ? "cogs_payment"
                : target === "company_opex"
                  ? "opex"
                  : "other_income",
            direction:
              target === "sales" || target === "other_income" ? "in" : "out",
          },
        }),
      ),
    () => {
      setCode("");
      setName("");
    },
  );
  return (
    <details>
      <summary>{c.title}</summary>
      <p className="muted">{c.hint}</p>
      <form
        className="p6-editor"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <FormSection>
          <Input
            label={c.code}
            required
            value={code}
            pattern="[a-z0-9_-]{1,60}"
            maxLength={60}
            onChange={(e) => setCode(e.target.value)}
          />
          <Input
            label={c.name}
            required
            value={name}
            maxLength={60}
            onChange={(e) => setName(e.target.value)}
          />
          <Select
            label={c.kind}
            value={target}
            onChange={(v) => setTarget(v as typeof target)}
            options={[
              { value: "sales", label: c.sales },
              { value: "other_income", label: c.income },
              { value: "cogs", label: c.cogs },
              { value: "company_opex", label: c.expense },
            ]}
          />
          <Failure error={save.error} />
          <Button type="submit" disabled={save.isPending}>
            {f.save}
          </Button>
        </FormSection>
      </form>
    </details>
  );
}
