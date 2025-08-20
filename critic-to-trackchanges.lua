-- critic-to-tracked.lua
-- Robust CriticMarkup -> true Word tracked changes (w:ins / w:del)

local id = 0
local function newid()
  id = id + 1
  return tostring(id)
end

-- Escape XML specials in text nodes
local function xml_escape(s)
  if not s then return "" end
  s = s:gsub("&", "&amp;")
  s = s:gsub("<", "&lt;")
  s = s:gsub(">", "&gt;")
  s = s:gsub('"', "&quot;")
  s = s:gsub("'", "&apos;")
  return s
end

-- Escape Lua pattern specials in a *token* (we only need to escape "-" here)
local function esc(token)
  return token:gsub("%-", "%%-")
end

-- Produce <w:del>...</w:del>
local function make_del(text)
  local x = string.format([[
<w:del w:id="%s" w:author="CriticMarkup" w:date="2025-01-01T00:00:00Z">
  <w:r><w:delText xml:space="preserve">%s</w:delText></w:r>
</w:del>]], newid(), xml_escape(text))
  return pandoc.RawInline("openxml", x)
end

-- Produce <w:ins>...</w:ins>
local function make_ins(text)
  local x = string.format([[
<w:ins w:id="%s" w:author="CriticMarkup" w:date="2025-01-01T00:00:00Z">
  <w:r><w:t xml:space="preserve">%s</w:t></w:r>
</w:ins>]], newid(), xml_escape(text))
  return pandoc.RawInline("openxml", x)
end

-- All allowed dash tokens (single or double; ASCII hyphen, en dash, em dash)
local TOKENS = { "-", "--", "–", "––", "—", "——" }

-- Find a CriticMarkup deletion allowing ANY opener/closer combination of tokens above.
-- Tries every (opener, closer) pair and returns the earliest match.
local function find_del(s, i)
  local best_s, best_e, best_open, best_del, best_close

  for _, open_tok in ipairs(TOKENS) do
    for _, close_tok in ipairs(TOKENS) do
      local pat = "{" .. esc(open_tok) .. "(.-)" .. esc(close_tok) .. "}"
      local s1, e1, del = s:find(pat, i)
      if s1 then
        if not best_s or s1 < best_s or (s1 == best_s and e1 < best_e) then
          best_s, best_e, best_open, best_del, best_close = s1, e1, open_tok, del, close_tok
        end
      end
    end
  end

  if not best_s then return nil end
  return best_s, best_e, best_open, best_del, best_close
end

-- Parse a string and return a list of Inlines with ins/del applied in-order.
local function parse_critic(s)
  local inlines = {}
  local i = 1
  while i <= #s do
    -- Substitution {~~old~>new~~}
    local s1, e1, old, new = s:find("{~~(.-)~>(.-)~~}", i)
    -- Deletion {--...--}  (tolerate – or —)
    local s2, e2, open, del, close = find_del(s, i)
    -- Insertion {++...++}
    local s3, e3, ins = s:find("{%+%+(.-)%+%+}", i)

    -- choose earliest match among any of the three
    local smin, kind = math.huge, nil
    if s1 and s1 < smin then smin, kind = s1, "sub" end
    if s2 and s2 < smin then smin, kind = s2, "del" end
    if s3 and s3 < smin then smin, kind = s3, "ins" end

    if not kind then
      -- no more critic markup
      table.insert(inlines, pandoc.Str(s:sub(i)))
      break
    end

    -- emit any plain text before the match
    if smin > i then
      table.insert(inlines, pandoc.Str(s:sub(i, smin - 1)))
    end

    if kind == "sub" then
      -- deletion then insertion
      table.insert(inlines, make_del(old))
      table.insert(inlines, make_ins(new))
      i = e1 + 1
    elseif kind == "del" then
      table.insert(inlines, make_del(del))
      i = e2 + 1
    elseif kind == "ins" then
      table.insert(inlines, make_ins(ins))
      i = e3 + 1
    end
  end
  return inlines
end

local stringify = pandoc.utils.stringify

-- Process a whole inline run so CriticMarkup can span Str/Space/etc.
function Inlines(inlines)
  local s = stringify(inlines)           -- join the run as text (preserves spaces)
  if not s:find("{", 1, true) then
    return nil                           -- no CriticMarkup → leave as-is
  end
  return parse_critic(s)                 -- reuse your existing parser to emit ins/del RawInline(openxml)
end

