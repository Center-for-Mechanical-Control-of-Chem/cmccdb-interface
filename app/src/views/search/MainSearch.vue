<!--
 Copyright 2023 Open Reaction Database Project Authors

 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 See the License for the specific language governing permissions and
 limitations under the License.
-->

<script>
import { reactionIdentifier } from "@/utils/reactionSummary"
import SearchOptions, {filterKeys} from "./SearchOptions"
import SearchResults from "./SearchResults"
import LoadingSpinner from "@/components/LoadingSpinner"
import reaction_pb from "cmccdb-schema"
import hexToUint from "@/utils/hexToUint"

export default {
  components: {SearchOptions, SearchResults, LoadingSpinner},
  data() {
    return {results: [], loading: false, searched: false, error: "", request: null, showOptions: true}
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
        if (!filterKeys.has(name) && !["database", "limit", "frequency_unit", "use_stereochemistry", "similarity"].includes(name)) continue
        for (const value of [].concat(values)) if (value?.trim()) params.append(name, value.trim())
      }
      this.searched = [...params.keys()].some(key => filterKeys.has(key))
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
      if (window.matchMedia("(max-width: 62rem)").matches) this.showOptions = false
      const database = this.$route.query.database
      this.$router.push({name: "search", query: database ? {...filters, database} : filters})
    }
  },
  beforeUnmount() { this.request?.abort() }
}
</script>

<template lang="pug">
main#search-main
  aside.search-options-container
    h1.title Filters & Options
    button.filter-toggle(type="button" aria-controls="filter-panel" :aria-expanded="showOptions" @click="showOptions = !showOptions") {{ showOptions ? "Hide filters" : "Filters & Options" }}
    #filter-panel.options-holder(:class="{collapsed: !showOptions}")
      nav.search-links(aria-label="Other search options")
        router-link(:to="{name: 'advanced-search', query: {database: $route.query.database}}") Advanced search
        a(href="/api/advanced-query" target="_blank" rel="noopener noreferrer") Search API reference
      SearchOptions(@searchOptions="updateSearchOptions")
  section.search-results(aria-label="Search results" :aria-busy="loading")
    LoadingSpinner(v-if="loading")
    p(v-else-if="error" role="alert") {{ error }}
    SearchResults(v-else-if="results.length" :searchResults="results")
    p(v-else-if="searched" role="status") No reactions match these filters.
    p(v-else) Choose filters and select Search. All filters must match.
</template>

<style lang="sass" scoped>
@import '@/styles/vars.sass'
#search-main
  display: grid
  grid-template-columns: min(40%, 31.25rem) minmax(0, 1fr)
  gap: 1rem
  width: 95%
  margin: 1rem auto
.search-options-container, .search-results
  min-width: 0
.title
  font-size: 2rem
  font-weight: 700
  margin: 0 0 .85rem
.options-holder
  padding: 1rem
  background: white
  border-radius: .25rem
  position: sticky
  top: 1rem
  max-height: calc(100vh - 2rem)
  overflow-y: auto
  box-sizing: border-box
.search-links
  display: flex
  flex-wrap: wrap
  gap: .25rem 1rem
  margin-bottom: 1rem
  a
    color: $bg-primary
    text-underline-offset: .15em
.filter-toggle
  display: none
@media (max-width: 62rem)
  #search-main
    grid-template-columns: minmax(0, 1fr)
  .title, .options-holder.collapsed
    display: none
  .filter-toggle
    display: block
    margin-bottom: .5rem
    font-weight: bold
    padding: .5rem 1rem
  .options-holder
    position: static
    max-height: none
    padding: .5rem
</style>
