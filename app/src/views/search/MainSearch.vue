<script>
import { reactionIdentifier } from "@/utils/reactionSummary"
import SearchOptions from "./SearchOptions"
import SearchResults from "./SearchResults"
import LoadingSpinner from "@/components/LoadingSpinner"
import reaction_pb from "cmccdb-schema"
import hexToUint from "@/utils/hexToUint"

export default {
  components: {SearchOptions, SearchResults, LoadingSpinner},
  data() {
    return {results: [], loading: false, searched: false, error: "", request: null}
  },
  watch: {
    "$route.query": {
      immediate: true,
      handler() { this.getSearchResults() }
    }
  },
  methods: {
    async getSearchResults() {
      this.request?.abort()
      this.request = null
      this.results = []
      this.error = ""
      const params = new URLSearchParams()
      for (const [name, values] of Object.entries(this.$route.query)) {
        for (const value of [].concat(values)) if (value) params.append(name, value)
      }
      this.searched = [...params.keys()].some(key => !["database", "limit"].includes(key))
      this.loading = this.searched
      if (!this.searched) return
      const request = new AbortController()
      this.request = request
      try {
        const response = await fetch(`/api/query?${params}`, {signal: request.signal})
        const body = await response.json()
        if (!response.ok || !Array.isArray(body)) {
          throw new Error(body?.message || `Search failed (HTTP ${response.status}).`)
        }
        if (this.request !== request || request.signal.aborted) return
        this.results = body.map(reaction => {
          reaction.data = reaction_pb.Reaction.deserializeBinary(hexToUint(reaction.proto)).toObject()
          reaction.reaction_id = reactionIdentifier(reaction)
          return reaction
        })
      } catch (error) {
        if (error.name !== "AbortError" && this.request === request) this.error = error.message
      } finally {
        if (this.request === request) this.loading = false
      }
    },
    updateSearchOptions(filters) {
      const database = this.$route.query.database
      this.$router.push({name: "search", query: database ? {...filters, database} : filters})
    }
  },
  beforeUnmount() { this.request?.abort() }
}
</script>

<template lang="pug">
main#search-main
  aside.search-panel
    h1 Search reactions
    p All supplied filters must match.
    nav.search-links(aria-label="Other search options")
      router-link(:to="{name: 'advanced-search', query: {database: $route.query.database}}") Advanced search
      a(href="/api/advanced-query" target="_blank" rel="noopener noreferrer") Search API reference
    SearchOptions(@searchOptions="updateSearchOptions")
  section.search-results(aria-label="Search results" :aria-busy="loading")
    LoadingSpinner(v-if="loading")
    p(v-else-if="error" role="alert") {{ error }}
    SearchResults(v-else-if="results.length" :searchResults="results")
    p(v-else-if="searched" role="status") No reactions match these filters.
    p(v-else) Choose at least one filter to search the database.
</template>

<style lang="sass" scoped>
@import '@/styles/vars.sass'
#search-main
  display: grid
  grid-template-columns: minmax(19rem, 24rem) minmax(0, 1fr)
  gap: 1.25rem
  width: 95%
  margin: 1rem auto
.search-panel
  align-self: start
  background: white
  border-radius: .35rem
  padding: 1rem
  h1
    margin: 0
    font-size: 1.5rem
  p
    margin: .45rem 0
  .search-links
    display: flex
    flex-wrap: wrap
    gap: .35rem 1rem
    margin: 0 0 .85rem
.search-results
  min-width: 0
@media (max-width: 800px)
  #search-main
    grid-template-columns: minmax(0, 1fr)
</style>
