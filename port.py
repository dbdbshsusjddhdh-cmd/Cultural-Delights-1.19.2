"""Edits the 26.1 sources so that they compile for 1.21.11. Run from the mod folder."""
import json
import pathlib
import re
import shutil
import subprocess

ROOT = pathlib.Path("src/main/java/com/baisylia/culturaldelights")


def edit(path, old, new, regex=False):
    """Replace in one file and report a pattern that no longer matches."""
    f = ROOT / path
    s = f.read_text(encoding="utf-8")
    s2, n = re.subn(old if regex else re.escape(old), new if regex else lambda m: new, s)
    if not n:
        print(f"port.py WARNING: no match in {path}: {old!r}")
    f.write_text(s2, encoding="utf-8")


def drop_if_block(path, mod):
    """Remove every `if (ModList.get().isLoaded(mod)) {...}` block."""
    f = ROOT / path
    s = f.read_text(encoding="utf-8")
    head = f'if (ModList.get().isLoaded("{mod}")) {{'
    while head in s:
        start = s.index(head)
        i, depth = start + len(head), 1
        while depth:
            depth += {"{": 1, "}": -1}.get(s[i], 0)
            i += 1
        s = s[:start] + s[i:]
    f.write_text(s, encoding="utf-8")


# 0. bring JEI support back (build.yml removes it before this script runs)
JEI_DIRS = [str(p) for p in subprocess.run(
    ["git", "ls-tree", "-r", "--name-only", "HEAD", "src"], capture_output=True, text=True, check=True
).stdout.splitlines() if "/integration/jei/" in p]
subprocess.run(["git", "checkout", "HEAD", "--", *JEI_DIRS], check=True)

original = json.loads(subprocess.run(
    ["git", "show", "HEAD:src/main/resources/fabric.mod.json"], capture_output=True, text=True, check=True
).stdout.lstrip("\ufeff"))
meta = pathlib.Path("src/main/resources/fabric.mod.json")
current = json.loads(meta.read_text(encoding="utf-8-sig"))
current["entrypoints"]["jei_mod_plugin"] = original["entrypoints"]["jei_mod_plugin"]
meta.write_text(json.dumps(current, indent=2), encoding="utf-8")

with open("build.gradle", "a", encoding="utf-8") as gradle:
    # JEI 27.3.0.12 for Fabric 1.21.11, only needed to compile
    gradle.write('\ndependencies { modCompileOnly "maven.modrinth:jei:UQ8y3qBc" }\n')


# 1. names that differ between 26.1 and 1.21.11, applied to every file
RENAMES = [
    ("net.fabricmc.fabric.api.menu.v1", "net.fabricmc.fabric.api.screenhandler.v1"),
    ("ExtendedMenuProvider", "ExtendedScreenHandlerFactory"),
    ("ExtendedMenuType", "ExtendedScreenHandlerType"),
    ("net.fabricmc.fabric.api.creativetab.v1", "net.fabricmc.fabric.api.itemgroup.v1"),
    ("CreativeModeTabEvents", "ItemGroupEvents"),
    ("MODIFY_OUTPUT_ALL", "MODIFY_ENTRIES_ALL"),
    ("FabricCreativeModeTabOutput", "FabricItemGroupEntries"),
    ("CompostableRegistry", "CompostingChanceRegistry"),
    ("FuelValueEvents", "FuelRegistryEvents"),
    ("ModelLayerRegistry", "EntityModelLayerRegistry"),
    (".addValidBlock(", ".addSupportedBlock("),
    ("ItemStackTemplate", "ItemStack"),
    ("GuiGraphicsExtractor", "GuiGraphics"),
]
for f in ROOT.rglob("*.java"):
    s = f.read_text(encoding="utf-8")
    for old, new in RENAMES:
        s = s.replace(old, new)
    f.write_text(s, encoding="utf-8")

# 2. recipes
(ROOT / "recipes/Serializers.java").write_text("""package com.baisylia.culturaldelights.recipes;

import com.mojang.serialization.MapCodec;
import net.minecraft.network.RegistryFriendlyByteBuf;
import net.minecraft.network.codec.StreamCodec;
import net.minecraft.world.item.crafting.Recipe;
import net.minecraft.world.item.crafting.RecipeSerializer;

final class Serializers {
    static <T extends Recipe<?>> RecipeSerializer<T> of(MapCodec<T> codec, StreamCodec<RegistryFriendlyByteBuf, T> stream) {
        return new RecipeSerializer<T>() {
            @Override
            public MapCodec<T> codec() {
                return codec;
            }

            @Override
            public StreamCodec<RegistryFriendlyByteBuf, T> streamCodec() {
                return stream;
            }
        };
    }
}
""", encoding="utf-8")

for name in ("VatRecipe", "OvenRecipe", "OvenShapedRecipe"):
    path = f"recipes/{name}.java"
    edit(path, "new RecipeSerializer<>(", "Serializers.of(")
    edit(path, r"public ItemStack assemble\(([^)]*)\)",
         r"public ItemStack assemble(\1, net.minecraft.core.HolderLookup.Provider registries)", regex=True)

for f in ROOT.rglob("*.java"):
    s = f.read_text(encoding="utf-8")
    s = re.sub(r"\b(output|getOutput\(\))\.create\(\)", r"\1.copy()", s)
    # 3. crafting remainders are plain stacks in 1.21.11
    s = re.sub(r"if \((\w+)\.getCraftingRemainder\(\) != null\)", r"if (!\1.getRecipeRemainder().isEmpty())", s)
    s = s.replace(".getCraftingRemainder().create()", ".getRecipeRemainder()")
    s = s.replace("getCraftingRemainder(ItemStack stack)", "getRecipeRemainder(ItemStack stack)")
    f.write_text(s, encoding="utf-8")

# 4. screens
for path in ("screens/VatScreen.java", "screens/OvenScreen.java"):
    edit(path, r"public void extractBackground\(GuiGraphics (\w+), int mouseX, int mouseY, float a\)",
         r"protected void renderBg(GuiGraphics \1, float a, int mouseX, int mouseY)", regex=True)
    edit(path, r"[ \t]*super\.extractBackground\([^)]*\);\n", "", regex=True)
    edit(path, "public void extractRenderState(", "public void render(")
    edit(path, "super.extractRenderState(", "super.render(")
    edit(path, "extractTooltip(", "renderTooltip(")
edit("screens/OvenScreen.java", r"[ \t]*this\.renderBackground\(guiGraphics, mouseX, mouseY\);\n", "", regex=True)
f = ROOT / "screens/OvenScreen.java"
s = f.read_text(encoding="utf-8")
s = re.sub(r"\n    protected void renderBackground\(.*?\n    \}\n", "", s, flags=re.S)
f.write_text(s, encoding="utf-8")

# 5. blocks
edit("block/ModBlocks.java", "name.properties().blockId().identifier()",
     "net.minecraft.core.registries.BuiltInRegistries.BLOCK.getKey(name)")

# 6. Supplementaries and Moonlight have no support in this port
edit("block/ModBlocks.java",
     r'\(p\) -> ModList\.get\(\)\.isLoaded\("supplementaries"\)\s*\?\s*SupplementariesCompat\.\w+\(p\)\s*:\s*new BeansBlock\(p\)',
     "(p) -> new BeansBlock(p)", regex=True)
drop_if_block("block/custom/BeansBlock.java", "supplementaries")
drop_if_block("CulturalDelights.java", "moonlight")
for path in ("block/ModBlocks.java", "block/custom/BeansBlock.java", "CulturalDelights.java"):
    edit(path, r"import [\w.]*(SupplementariesCompat|MoonlightCompat|supplementaries\.reg\.ModRegistry);\n", "", regex=True)
for path in ("block/custom/RopeBeansBlock.java", "block/custom/StickBeansBlock.java"):
    (ROOT / path).unlink(missing_ok=True)
for path in ("integration/supplementaries", "integration/moonlight"):
    shutil.rmtree(ROOT / path, ignore_errors=True)

# 7. callers of assemble need the registries too
edit("block/entity/custom/VatBlockEntity.java", "recipe.assemble(wrapper)",
     "recipe.assemble(wrapper, entity.level.registryAccess())")

# 8. farmer trades: 1.21.11 cannot read the villager_trade files, so register them in code
(ROOT / "ModTrades.java").write_text("""package com.baisylia.culturaldelights;

import net.fabricmc.fabric.api.object.builder.v1.trade.TradeOfferHelper;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.npc.villager.VillagerProfession;
import net.minecraft.world.entity.npc.villager.VillagerTrades;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.item.Items;
import net.minecraft.world.item.trading.ItemCost;
import net.minecraft.world.item.trading.MerchantOffer;

final class ModTrades {
    static void register() {
        TradeOfferHelper.registerVillagerOffers(VillagerProfession.FARMER, 1, trades -> {
            trades.add(buys("cucumber", 22));
            trades.add(buys("eggplant", 15));
            trades.add(buys("white_eggplant", 20));
            trades.add(buys("corn_cob", 15));
            trades.add(buys("avocado", 20));
        });
    }

    private static VillagerTrades.ItemListing buys(String name, int count) {
        return (level, trader, random) -> {
            Item item = BuiltInRegistries.ITEM.getValue(Identifier.fromNamespaceAndPath("culturaldelights", name));
            return new MerchantOffer(new ItemCost(item, count), new ItemStack(Items.EMERALD), 10, 2, 0.02F);
        };
    }
}
""", encoding="utf-8")
edit("CulturalDelights.java", r"(void onInitialize\(\)\s*\{)", r"\1\n        ModTrades.register();", regex=True)

# 9. JEI timer text
for path in ("integration/jei/OvenRecipeCategory.java", "integration/jei/OvenShapedRecipeCategory.java"):
    edit(path, "guiGraphics.text(", "guiGraphics.drawString(")

print("port.py done")
