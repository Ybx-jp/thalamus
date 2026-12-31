### net/http/http_cache.cc

std::optional<std::string> HttpCache::GenerateCacheKey(
    const GURL& url,
    int load_flags,
    const NetworkIsolationKey& network_isolation_key,
    std::optional<int64_t> upload_data_identifier,
    bool is_subframe_document_resource,
    bool is_mainframe_navigation,
    bool is_shared_resource,
    std::optional<url::Origin> initiator,
    bool include_url) {
  std::string isolation_key;
  if (IsSplitCacheEnabled()) {
    // Requests with a transient NetworkIsolationKey should not be cached when
    // network state partitioning is enabled. Transient keys have no persistent
    // string representation, and caching them could cause cross-site leaks.
    if (network_isolation_key.IsTransient()) {
      return std::nullopt;
    }

bool HttpCache::IsSplitCacheEnabled() {
  return base::FeatureList::IsEnabled(
             features::kSplitCacheByNetworkIsolationKey) ||
         g_enable_split_cache;
}

### net/http/http_cache_transaction.cc

  std::optional<std::string> cache_key =
      HttpCache::GenerateCacheKeyForRequest(request_);

  // If no cache key is generated from this request, treat that the same way we
  // do other pass-through cases. This prevents resources whose origin is opaque
  // from being cached. Blink's memory cache should take care of reusing
  // resources within the current page load, but otherwise a resource with an
  // opaque top-frame origin won’t be used again. Also, if the request does not
  // have a top frame origin, bypass the cache otherwise resources from
  // different pages could share a cached entry in such cases.
  if (!should_pass_through && cache_key.has_value()) {
    cache_key_ = *cache_key;

### net/base/network_isolation_key.cc

bool NetworkIsolationKey::IsTransient() const {
  if (IsEmpty()) {
    return true;
  }
  return IsOpaque();
}

bool NetworkIsolationKey::IsOpaque() const {
  if (GetTopFrameSite()->opaque()) {
    return true;
  }
  if (GetFrameSite()->opaque()) {
    return true;
  }
  if (GetNonce().has_value()) {
    return true;
  }
  return false;
}
