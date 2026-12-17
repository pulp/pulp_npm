# Filter Package Content

Use the npm content endpoint to find one exact package release. Combine the full package
`name`, literal `version`, and `repository_version` href to limit the results to one
repository snapshot:

```bash
curl --get "$BASE_ADDR/pulp/$DOMAIN/api/v3/content/npm/packages/" \
  --data-urlencode 'name=@scope/example' \
  --data-urlencode 'version=1.0.0-rhlw.2+build.1' \
  --data-urlencode "repository_version=$REPOSITORY_VERSION_HREF"
```

For an unscoped package, use its name without a scope. Version matching uses the exact
stored string, including prerelease and build metadata; it does not interpret semantic
version ranges. Query encoding preserves a literal `+` rather than treating it as a space.
A missing release returns an empty collection.

Omit `version` to list all releases matching the other filters. Both filtered and
unfiltered listings support the usual `limit` and `offset` pagination parameters.
