import { Notification } from "@canonical/react-components";

function ListingGuidance() {
  return (
    <Notification
      severity="information"
      title="How to get your charm publicly listed"
      messageElement="div"
    >
      <p>
        Unlisted charms do not appear in Charmhub Search. Publishers may not
        change this themselves, listing requires a one-off review by the
        Charmhub team.
      </p>
      <ol>
        <li>
          Release at least one revision to a channel with{" "}
          <code>charmcraft upload</code> and <code>charmcraft release</code>.
          Refer{" "}
          <a href="https://canonical.com/juju/docs/charmcraft/4/howto/manage-charms/#publish-a-charm">
            Charmcraft: Publish a Charm
          </a>
        </li>
        <li>
          Please make sure your charm meets the listing requirements: Working
          Functionality, Automated CI, Integration tests and Documentation.
          Refer{" "}
          <a href="https://canonical.com/juju/docs/ops/latest/howto/make-your-charm-discoverable">
            How to make your Charm Discoverable
          </a>
        </li>
        <li>
          Open a listing request in{" "}
          <a href="https://github.com/canonical/charmhub-listing-review">
            <code>canonical/charmhub-listing-review</code>
          </a>
          . This is not a code review. Once it passes, the store team lists you
          charm.
        </li>
      </ol>
    </Notification>
  );
}

export default ListingGuidance;
