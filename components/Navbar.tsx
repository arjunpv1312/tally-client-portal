"use client";

import type { ComponentProps } from "react";
import { AppHeader, type HeaderNavItem } from "@/components/AppHeader";

export type NavbarProps = ComponentProps<typeof AppHeader>;
export type { HeaderNavItem };

export function Navbar(props: NavbarProps) {
  return <AppHeader {...props} />;
}

export default Navbar;
