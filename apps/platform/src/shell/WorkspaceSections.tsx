import { SlowRequest } from "./SlowRequest";
import { HelpCenter } from "../help/Help";
import { p22 } from "../i18n/p22";
import { Suspense } from "react";
import { shell as s } from "../i18n/shell";
import { Button, PageHeader, EmptyState } from "../ui/primitives";
import { Registry, Details, SectionStub } from "./Screens";
import { Team, Products, Finance, Feedback, Supply, SettingsScreen, PlatformGuide, Sales, Day, Tasks, TaskDetails, Tables, Insights, Reports, Factory, Packaging, NewProducts, Editor, Autopilot } from "./WorkspaceRoutes";
import { useWorkspaceShell } from "./useWorkspaceShell";

export function renderSection({
  me,
  pathname,
  go,
  update,
  address,
  setCreate,
  setInsightTask,
  setSelected,
  sectionName,
  section,
  permitted,
  activeObject,
  openObject,
  pref,
  title,
}: Pick<ReturnType<typeof useWorkspaceShell>,
  "me" | "pathname" | "go" | "update" | "address" | "setCreate" | "setInsightTask" | "setSelected" | "sectionName" | "section" | "permitted" | "activeObject" | "openObject" | "pref" | "title"
>) {
  return (
    !permitted ? (
      <EmptyState
        title={s.unavailable}
        reason={s.forbidden}
        action={<Button onClick={() => go("/home")}>{s.sections.home}</Button>}
      />
    ) : sectionName === "help" ? (
      new URL(address, "https://platform.invalid").searchParams.get("section") === "platform-guide"
        ? <Suspense fallback={<SlowRequest />}><PlatformGuide me={me} /></Suspense>
        : <HelpCenter />
    ) : section === "tables" ? (
      <Suspense fallback={<SlowRequest />}>
        <Tables
          me={me}
          id={activeObject?.id}
          select={openObject}
          go={go}
        />
      </Suspense>
    ) : section === "insights" ? (
      <Suspense fallback={<SlowRequest />}>
        <Insights
          me={me}
          go={go}
          create={(context) => {
            setInsightTask(context);
            setCreate(true);
          }}
        />
      </Suspense>
    ) : section === "reports" ? (
      <Suspense fallback={<SlowRequest />}>
        <Reports
          me={me}
          id={activeObject?.id}
          select={openObject}
          go={go}
        />
      </Suspense>
    ) : section === "team" ? (
      <Suspense fallback={<SlowRequest />}>
        <Team
          me={me}
          title={title}
          id={activeObject?.id}
          select={openObject}
          go={go}
        />
      </Suspense>
    ) : activeObject ? (
      <section
        className={
          activeObject.kind === "product"
            ? "product-page"
            : "panel"
        }
      >
        <Suspense fallback={<SlowRequest />}>
          {activeObject.kind === "task" ? (
            <TaskDetails
              key={activeObject.id}
              id={activeObject.id}
              select={openObject}
            />
          ) : (
            <Details item={activeObject} />
          )}
        </Suspense>
      </section>
    ) : section === "home" ? (
      <Suspense fallback={<SlowRequest />}>
        <Day me={me} select={openObject} go={go} createTask={me.permissions.includes("tasks.write") ? () => setCreate(true) : undefined} />
      </Suspense>
    ) : section === "tasks" ? (
      <Suspense fallback={<SlowRequest />}>
        <Tasks
          me={me}
          update={update}
          select={openObject}
          inspect={setSelected}
          create={() => setCreate(true)}
        />
      </Suspense>
    ) : section === "sales" ? (
      <Suspense fallback={<SlowRequest />}>
        <Sales me={me} update={update} select={openObject} />
      </Suspense>
    ) : section === "feedback" ? (
      <Suspense fallback={<SlowRequest />}>
        <Feedback me={me} update={update} />
      </Suspense>
    ) : section === "editor" &&
      new URL(address, location.origin).searchParams.get(
        "tab",
      ) === "packaging" &&
      me.permissions.includes("design.read") ? (
      <Suspense fallback={<SlowRequest />}>
        <PageHeader
          title={p22.packaging}
          subtitle=""
          action={
            <Button onClick={() => go("/editor")}>
              {p22.backToImages}
            </Button>
          }
        />
        <Packaging me={me} skuId={new URL(address, location.origin).searchParams.get("sku") ?? undefined} />
      </Suspense>
    ) : section === "editor" ? (
      <Suspense fallback={<SlowRequest />}>
        <Editor
          me={me}
          action={me.permissions.includes("design.read") ? (
            <Button onClick={() => go("/editor?tab=packaging")}>{p22.packaging}</Button>
          ) : undefined}
        />
      </Suspense>
    ) : section === "products" ? (
      <Products
        me={me}
        select={openObject}
        inspect={setSelected}
      />
    ) : section === "factory" ? (
      <Suspense fallback={<SlowRequest />}>
        <Factory key={address} me={me} />
      </Suspense>
    ) : section === "finance" ? (
      <Finance me={me} />
    ) : ["products", "tasks", "tables", "reports"].includes(
        section,
      ) ? (
      <Registry
        section={
          section as
            "products" | "tasks" | "tables" | "reports"
        }
        select={openObject}
        inspect={setSelected}
      />
    ) : section === "supply" ? (
      <Suspense fallback={<SlowRequest />}>
        <Supply key={address} me={me} select={openObject} />
      </Suspense>
    ) : section === "new-products" ? (
      <Suspense fallback={<SlowRequest />}>
        <NewProducts me={me} go={go} />
      </Suspense>
    ) : section === "settings" ? (
      <Suspense fallback={<SlowRequest />}>
        <SettingsScreen
          key={pathname}
          me={me}
          profile={pref}
          go={go}
        />
      </Suspense>
    ) : section === "autopilot" ? (
      <Suspense fallback={<SlowRequest />}>
        <Autopilot me={me} select={openObject} />
      </Suspense>
    ) : (
      <SectionStub section={section} />
    )
  );
}
