import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("../api", async (importOriginal) => {
  const real = await importOriginal<typeof import("../api")>();
  return { ...real, api: { ...real.api, post: (...args: unknown[]) => post(...args) } };
});

import Login from "./Login";

beforeEach(() => post.mockReset());

describe("Sign-in page", () => {
  it("keeps the Sign in button enabled and validates on submit", async () => {
    render(<Login onSignedIn={() => {}} />);
    const button = screen.getByRole("button", { name: "Sign in" });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(await screen.findByText("Enter your email and password.")).toBeVisible();
    expect(post).not.toHaveBeenCalled();
  });

  it("signs in with autofilled values that never fired a change event", async () => {
    post.mockResolvedValue({ ok: true });
    const onSignedIn = vi.fn();
    const { container } = render(<Login onSignedIn={onSignedIn} />);
    // what Chrome autofill does: values appear in the DOM without React seeing them
    (container.querySelector('input[name="email"]') as HTMLInputElement).value = "admin@lusakasolar.test";
    (container.querySelector('input[name="password"]') as HTMLInputElement).value = "secret-password";
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    await waitFor(() => expect(onSignedIn).toHaveBeenCalled());
    expect(post).toHaveBeenCalledWith("/auth/login", { email: "admin@lusakasolar.test", password: "secret-password" });
  });

  it("shows and hides the password with a labelled button, keeping autofilled values", () => {
    render(<Login onSignedIn={() => {}} />);
    const input = screen.getByLabelText("Password") as HTMLInputElement;
    expect(input).toHaveAttribute("type", "password");
    input.value = "autofilled-secret"; // no change event, as with browser autofill
    fireEvent.click(screen.getByRole("button", { name: "Show password" }));
    expect(input).toHaveAttribute("type", "text");
    expect(input.value).toBe("autofilled-secret");
    const hide = screen.getByRole("button", { name: "Hide password" });
    expect(hide).toHaveAttribute("aria-pressed", "true");
    expect(hide).toHaveAttribute("aria-controls", input.id);
    fireEvent.click(hide);
    expect(input).toHaveAttribute("type", "password");
  });

  it("explains how to reset a forgotten password, with no sign-up link", () => {
    render(<Login onSignedIn={() => {}} />);
    const toggle = screen.getByRole("button", { name: "Forgot password?" });
    expect(screen.queryByText(/Ask your company's Admin to reset it/)).not.toBeVisible();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(/Ask your company's Admin to reset it/)).toBeVisible();
    expect(screen.queryByText(/sign up|create an account|register/i)).toBeNull();
  });

  it("shows the Tumi mark and keeps the illustration out of the accessibility tree", () => {
    const { container } = render(<Login onSignedIn={() => {}} />);
    expect(screen.getByText("Tumi")).toBeInTheDocument();
    expect(container.querySelector(".t-login-art")).toHaveAttribute("aria-hidden", "true");
  });
});
