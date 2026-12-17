import { render, screen } from "@testing-library/react";
import "@testing-library/jest-dom";

import Settings from "../Settings";

import { packageDataState } from "../../../state/atoms";
import { mockPackage } from "../../../mocks";
import JotaiTestProvider from "../../../../test-utils/JotaiTestProvider";

describe("Settings", () => {
  test("displays package status", () => {
    render(
      <JotaiTestProvider initialValues={[[packageDataState, mockPackage]]}>
        <Settings />
      </JotaiTestProvider>
    );

    expect(screen.getByText("Published (Listed)")).toBeInTheDocument();
  });

  test("does not show listing guidance for listed charms", () => {
    render(
      <JotaiTestProvider initialValues={[[packageDataState, mockPackage]]}>
        <Settings />
      </JotaiTestProvider>
    );

    expect(
      screen.queryByText("How to get your charm publicly listed")
    ).not.toBeInTheDocument();
  });

  test("shows listing guidance for unlisted charms", () => {
    render(
      <JotaiTestProvider
        initialValues={[[packageDataState, { ...mockPackage, unlisted: true }]]}
      >
        <Settings />
      </JotaiTestProvider>
    );

    expect(screen.getByText("Published (Unlisted)")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Open a listing request" })
    ).toHaveAttribute(
      "href",
      "https://github.com/canonical/charmhub-listing-review/issues/new?template=listing-request.yml"
    );
  });
});
