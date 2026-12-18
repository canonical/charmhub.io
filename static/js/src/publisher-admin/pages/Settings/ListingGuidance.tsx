import { Notification } from "@canonical/react-components";

function ListingGuidance() {
  return (
    <Notification
      severity="information"
      title="How to get your charm publicly listed"
      messageElement="div"
    >
      <p>
        Unlisted charms do not appear in search results, but anyone who knows
        their name can deploy a public release. To get your charm publicly
        listed, it needs a stable release and must pass a one-off listing
        review.
      </p>
      <ol>
        <li>
          Release a revision to the <code>stable</code> risk of your charm's
          default track with <code>charmcraft upload</code> and{" "}
          <code>charmcraft release</code>. Charmhub only shows charms in search
          once they have a stable release on the default track. See{" "}
          <a href="https://canonical.com/juju/docs/charmcraft/4/howto/manage-charms/#publish-a-charm">
            Charmcraft: Publish a charm
          </a>
          .
        </li>
        <li>
          Make sure your charm meets the public listing criteria: it works as
          intended, CI releases it automatically to an edge channel, and it has
          integration tests and documentation. See{" "}
          <a href="https://canonical.com/juju/docs/ops/latest/howto/make-your-charm-discoverable/">
            How to make your charm discoverable
          </a>
          .
        </li>
        <li>
          <a href="https://github.com/canonical/charmhub-listing-review/issues/new?template=listing-request.yml">
            Open a listing request
          </a>{" "}
          on GitHub. Once the review confirms that your charm meets the
          criteria, the store team lists it.
        </li>
      </ol>
    </Notification>
  );
}

export default ListingGuidance;
