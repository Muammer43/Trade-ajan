package com.quantforge.ultimate.core.util

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.longOrNull

/** Null-safe accessors for backend JSON. Missing or null values stay null; nothing is invented. */
fun JsonObject?.obj(key: String): JsonObject? = (this?.get(key) as? JsonObject)
fun JsonObject?.arr(key: String): JsonArray = (this?.get(key) as? JsonArray) ?: JsonArray(emptyList())
fun JsonObject?.str(key: String): String? = (this?.get(key) as? JsonPrimitive)?.takeIf { it !is JsonNull }?.let {
    if (it.isString) it.content else it.content
}
fun JsonObject?.dbl(key: String): Double? = (this?.get(key) as? JsonPrimitive)?.takeIf { it !is JsonNull }?.doubleOrNull
fun JsonObject?.lng(key: String): Long? = (this?.get(key) as? JsonPrimitive)?.takeIf { it !is JsonNull }?.let {
    it.longOrNull ?: it.doubleOrNull?.toLong()
}
fun JsonObject?.int(key: String): Int? = lng(key)?.toInt()
fun JsonObject?.bool(key: String): Boolean? = (this?.get(key) as? JsonPrimitive)?.takeIf { it !is JsonNull }?.booleanOrNull
fun JsonObject?.has(key: String): Boolean = this?.get(key)?.let { it !is JsonNull } == true

val JsonElement.objOrNull: JsonObject? get() = this as? JsonObject
fun JsonArray.objects(): List<JsonObject> = mapNotNull { it as? JsonObject }
fun JsonArray.doubles(): List<Double> = mapNotNull { (it as? JsonPrimitive)?.doubleOrNull }

/** [[ts, value], ...] -> list of pairs. */
fun JsonArray.points(): List<Pair<Double, Double>> = mapNotNull { e ->
    val a = e as? JsonArray ?: return@mapNotNull null
    val x = (a.getOrNull(0) as? JsonPrimitive)?.doubleOrNull
    val y = (a.getOrNull(1) as? JsonPrimitive)?.doubleOrNull
    if (x != null && y != null) x to y else null
}

/** {"k": v} map of numbers. */
fun JsonObject?.numberMap(key: String): List<Pair<String, Double>> =
    obj(key)?.entries?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.doubleOrNull?.let { k to it } } ?: emptyList()
