import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, X } from "lucide-react";
import { Dialog } from "radix-ui";
import {
  createContext,
  type FormEvent,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { ApiError, api } from "../lib/api";
import { Button, ErrorBox } from "./basics";
import { PasswordField } from "./fields";

export function Modal({
  title,
  text,
  open,
  onClose,
  children,
}: {
  title: string;
  text?: ReactNode;
  open: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <Dialog.Root open={open} onOpenChange={(now) => !now && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-[#00000080]" />
        <Dialog.Content
          {...(text ? {} : { "aria-describedby": undefined })}
          className="fixed inset-x-4 top-1/2 z-40 mx-auto max-h-[90dvh] max-w-xl -translate-y-1/2 overflow-y-auto rounded-card border bg-surface p-6 text-text"
        >
          <div className="flex items-start justify-between gap-4">
            <Dialog.Title className="text-xl leading-7 font-semibold">{title}</Dialog.Title>
            <Dialog.Close
              aria-label={t("common.close")}
              className="-m-2 inline-flex size-11 shrink-0 items-center justify-center text-muted hover:text-text"
            >
              <X aria-hidden className="size-5" />
            </Dialog.Close>
          </div>
          {text && <Dialog.Description className="mt-2">{text}</Dialog.Description>}
          <div className="mt-5">{children}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

/** Title is the question, text says exactly what will happen, the button repeats the action. */
export interface Question {
  title: string;
  text: string;
  button: string;
  danger?: boolean;
}

interface Helpers {
  /** With `undo`, the message stays longer and offers to take the change back. */
  say: (message: string, undo?: () => Promise<unknown>) => void;
  confirm: (question: Question) => Promise<boolean>;
  /** Runs an action, and asks for the password in between when the server wants it. */
  guarded: <T>(action: () => Promise<T>) => Promise<T>;
}
const Context = createContext<Helpers | null>(null);

export function useHelpers(): Helpers {
  const found = useContext(Context);
  if (!found) throw new Error("Overlays is missing");
  return found;
}

/** The person closed the password question: not an error, nothing happened. */
export class Cancelled extends Error {}

export function Overlays({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const [message, setMessage] = useState<{ text: string; undo?: () => Promise<unknown> } | null>(null);
  const queries = useQueryClient();
  const [question, setQuestion] = useState<Question | null>(null);
  const [asking, setAsking] = useState(false);
  const answer = useRef<(value: boolean) => void>(() => {});
  const timer = useRef(0);

  const say = useCallback((text: string, undo?: () => Promise<unknown>) => {
    window.clearTimeout(timer.current);
    setMessage({ text, undo });
    timer.current = window.setTimeout(() => setMessage(null), undo ? 15_000 : 6000);
  }, []);
  const takeBack = useMutation({
    mutationFn: (undo: () => Promise<unknown>) => undo(),
    onSuccess: () => say(t("common.undone")),
    onError: (error) =>
      say(error instanceof ApiError ? `${error.title} ${error.fix}` : t("errors.unknown.title")),
    onSettled: () => {
      queries.removeQueries({ type: "inactive" });
      return queries.invalidateQueries();
    },
  });
  const confirm = useCallback((next: Question) => {
    setQuestion(next);
    return new Promise<boolean>((resolve) => {
      answer.current = resolve;
    });
  }, []);
  const guarded = useCallback(async <T,>(action: () => Promise<T>): Promise<T> => {
    try {
      return await action();
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== "password_again") throw error;
      setAsking(true);
      const typed = await new Promise<boolean>((resolve) => {
        answer.current = resolve;
      });
      if (!typed) throw new Cancelled();
      return action();
    }
  }, []);
  const helpers = useMemo(() => ({ say, confirm, guarded }), [say, confirm, guarded]);

  const close = (value: boolean) => {
    setQuestion(null);
    setAsking(false);
    answer.current(value);
  };
  return (
    <Context.Provider value={helpers}>
      {children}
      <Modal
        open={question !== null}
        title={question?.title ?? ""}
        text={question?.text}
        onClose={() => close(false)}
      >
        <div className="flex flex-wrap gap-3">
          <Button look={question?.danger ? "danger" : "primary"} onClick={() => close(true)}>
            {question?.button}
          </Button>
          <Button onClick={() => close(false)}>{t("common.cancel")}</Button>
        </div>
      </Modal>
      <Modal
        open={asking}
        title={t("password.againTitle")}
        text={t("password.againText")}
        onClose={() => close(false)}
      >
        <PasswordAgain done={() => close(true)} />
      </Modal>
      <div
        role="status"
        className="pointer-events-none fixed inset-x-4 bottom-20 z-50 flex justify-center lg:bottom-6"
      >
        {message && (
          <div className="pointer-events-auto flex items-center gap-3 rounded-control border border-control bg-surface px-5 py-3 shadow-lg">
            <CheckCircle2 aria-hidden className="size-5 text-success" />
            <span>{message.text}</span>
            {message.undo && (
              <Button
                look="quiet"
                busy={takeBack.isPending}
                onClick={() => message.undo && takeBack.mutate(message.undo)}
              >
                {t("common.undo")}
              </Button>
            )}
          </div>
        )}
      </div>
    </Context.Provider>
  );
}

function PasswordAgain({ done }: { done: () => void }) {
  const { t } = useTranslation();
  const [password, setPassword] = useState("");
  const send = useMutation({
    mutationFn: () => api("POST", "/auth/confirm-password", { password }),
    onSuccess: done,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    send.mutate();
  };
  const inField = send.error instanceof ApiError && send.error.fields.length > 0;
  return (
    <form onSubmit={submit} className="space-y-5">
      <PasswordField
        label={t("password.yours")}
        help="your_password"
        name="password"
        autoComplete="current-password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        error={send.error}
        required
        autoFocus
      />
      {!inField && <ErrorBox error={send.error} />}
      <Button type="submit" look="primary" busy={send.isPending}>
        {t("common.continue")}
      </Button>
    </form>
  );
}

/** A change on the server: shows it is busy, says when it is done, and refreshes what it touched. */
export function useChange<In, Out>(options: {
  run: (input: In) => Promise<Out>;
  done?: string | ((result: Out) => string);
  /** How to take the change back, if that is possible. */
  undo?: (result: Out) => () => Promise<unknown>;
  refresh?: string[];
  after?: (result: Out) => void;
}) {
  const { say, guarded } = useHelpers();
  const queries = useQueryClient();
  const change = useMutation({
    mutationFn: (input: In) => guarded(() => options.run(input)),
    onSuccess: async (result) => {
      if (options.done)
        say(typeof options.done === "string" ? options.done : options.done(result), options.undo?.(result));
      options.after?.(result);
      // Pages that are not open now must not start with an old answer: their forms would keep it.
      queries.removeQueries({ type: "inactive" });
      await Promise.all((options.refresh ?? []).map((key) => queries.invalidateQueries({ queryKey: [key] })));
    },
  });
  const error = change.error instanceof Cancelled ? null : change.error;
  return { ...change, error };
}
